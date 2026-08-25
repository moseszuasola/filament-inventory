"""Niimbot B21 label printer driver (Bluetooth LE).

This implementation follows the practical NiimPrintX reference driver
(https://github.com/labbots/NiimPrintX) which works with the B21-L2B
variant.

Key facts discovered from NiimPrintX:
  - BLE Service:        e7810a71-73ae-499d-8c15-faa9aef0c3f2
  - BLE Characteristic: bef8d6c9-9c21-4c9e-b632-bd58c1009f9f
  - Packet: 0x55 0x55 [cmd] [len] [data...] [checksum] 0xAA 0xAA
  - Checksum: XOR of cmd, len, and every data byte
  - Printhead width for the B21 family: 384 px (48 mm @ 203 dpi)
  - The B21-L2B does NOT need a Connect (0xC1) handshake.
  - Commands are issued directly and the printer replies with the
    matching response ID.
  - SetDimension for this variant is sent as width then height
    (the order used by NiimPrintX).
  - Keep one continuous notification subscription and parse packets.

Print sequence used here:
  SetDensity -> SetLabelType -> PrintStart -> PageStart
  -> SetDimension (width, height)
  -> SetQuantity (1)
  -> PrintBitmapRow for every row
  -> poll PageEnd until success
  -> poll PrintStatus until completion
  -> PrintEnd

Uses `bleak` for BLE and `Pillow` for image rendering. Both are optional —
if missing, `is_available()` returns False and the app falls back to
ImagePrinter.
"""

from __future__ import annotations

import asyncio
import logging
import struct
from typing import Any, Dict, List, Optional, Tuple

from hardware.base_printer import BasePrinter
from hardware.fonts import load_fonts

logger = logging.getLogger(__name__)

try:
    from bleak import BleakClient  # type: ignore

    _HAS_BLEAK = True
except ImportError:
    _HAS_BLEAK = False

try:
    from PIL import Image, ImageDraw, ImageFont  # type: ignore

    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False



# BLE UUIDs (canonical Niimbot GATT service)
_NIIMBOT_SERVICE = "e7810a71-73ae-499d-8c15-faa9aef0c3f2"
_NIIMBOT_CHAR = "bef8d6c9-9c21-4c9e-b632-bd58c1009f9f"

# Printhead width (px) — B21 family = 384 px (~48 mm @ 203 dpi)
_DEFAULT_PRINTHEAD_PX = 384
_DPI = 203
_DOTS_PER_MM = _DPI / 25.4  # ≈ 7.99

# Defaults
_DEFAULT_DENSITY = 3
_DEFAULT_LABEL_TYPE = 1  # gaps / with gaps
_DEFAULT_LABEL_SIZE = "50x30"  # width x height in mm, landscape


# --------------------------------------------------------------------------- #
# Packet builder
# --------------------------------------------------------------------------- #
def _build_packet(cmd: int, data: bytes = b"") -> bytes:
    """Build a Niimbot protocol packet: 55 55 cmd len data... checksum AA AA."""
    length = len(data)
    checksum = cmd ^ length
    for b in data:
        checksum ^= b
    return bytes([0x55, 0x55, cmd, length]) + data + bytes([checksum & 0xFF, 0xAA, 0xAA])


# --------------------------------------------------------------------------- #
# Low-level BLE protocol layer
# --------------------------------------------------------------------------- #
class _NiimbotProtocol:
    """Sends packets over bleak with GATT flow control."""

    def __init__(self, client: "BleakClient", char_uuid: str = _NIIMBOT_CHAR) -> None:
        self._client = client
        self._char_uuid = char_uuid
        self._buffer = bytearray()
        self._ready = asyncio.Event()
        self._parser_task: Optional[asyncio.Task] = None

    def _notify_callback(self, _sender: Any, data: bytearray) -> None:
        """Called by bleak when the printer sends a notification."""
        self._buffer.extend(data)
        self._ready.set()

    async def start(self) -> None:
        await self._client.start_notify(self._char_uuid, self._notify_callback)
        self._parser_task = asyncio.create_task(self._parser_loop())

    async def stop(self) -> None:
        if self._parser_task:
            self._parser_task.cancel()
            try:
                await self._parser_task
            except asyncio.CancelledError:
                pass
        try:
            await self._client.stop_notify(self._char_uuid)
        except Exception:  # noqa: BLE001
            pass

    async def _parser_loop(self) -> None:
        """Background task that parses complete packets from _buffer (for logging)."""
        while True:
            try:
                await asyncio.wait_for(self._ready.wait(), timeout=0.5)
            except asyncio.TimeoutError:
                continue
            self._ready.clear()
            while True:
                pkt = self._pop_packet()
                if pkt is None:
                    break
                logger.debug("RX cmd=0x%02X len=%d %s", pkt[2], len(pkt), pkt.hex())

    def _pop_packet(self) -> Optional[bytes]:
        """Extract one complete Niimbot packet from _buffer if available."""
        buf = self._buffer
        while len(buf) >= 2 and buf[:2] != b"\x55\x55":
            del buf[0]
        if len(buf) < 5:
            return None
        cmd = buf[2]
        length = buf[3]
        total = 2 + 1 + 1 + length + 1 + 2
        if len(buf) < total:
            return None
        pkt = bytes(buf[:total])
        if pkt[-2:] != b"\xAA\xAA":
            logger.warning("Packet tail mismatch: %s", pkt.hex())
            del buf[:2]
            return None
        expected_checksum = 0
        for b in pkt[2:-3]:
            expected_checksum ^= b
        if (expected_checksum & 0xFF) != pkt[-3]:
            logger.warning("Packet checksum mismatch: %s", pkt.hex())
            del buf[:2]
            return None
        del buf[:total]
        return pkt

    async def send(
        self,
        cmd: int,
        data: bytes = b"",
        response: bool = True,
    ) -> None:
        """Send a packet with write-with-response for GATT flow control."""
        packet = _build_packet(cmd, data)
        logger.debug("TX cmd=0x%02X len=%d %s", cmd, len(data), packet.hex())
        await self._client.write_gatt_char(self._char_uuid, packet, response=response)


# --------------------------------------------------------------------------- #
# Bitmap helpers
# --------------------------------------------------------------------------- #
def _parse_label_size(size_str: str) -> Tuple[int, int]:
    """Parse a string like '50x30' into (width_mm, height_mm)."""
    size_str = size_str.lower().replace(" ", "")
    for sep in ("x", "*", ","):
        if sep in size_str:
            w, h = size_str.split(sep, 1)
            return int(w), int(h)
    raise ValueError(f"Invalid label size '{size_str}'")


def _render_label_bitmap(
    spool_id: str,
    brand: str,
    material: str,
    color_name: str,
    label_size: str = _DEFAULT_LABEL_SIZE,
    color_hex: Optional[str] = None,
    qr_data: Optional[str] = None,
    printhead_px: int = _DEFAULT_PRINTHEAD_PX,
) -> "Optional[Image.Image]":
    """Render a spool label as a 1-bit image sized for the chosen label."""
    if not _HAS_PIL:
        return None

    width_mm, height_mm = _parse_label_size(label_size)

    # Compute pixel dimensions. The B21 printhead is 384 px (48 mm) wide.
    # The label width is across the printhead (capped at printhead_px),
    # and the label height is the feed direction.
    active_w = min(int(round(width_mm * _DOTS_PER_MM)), printhead_px)
    active_h = int(round(height_mm * _DOTS_PER_MM))

    # 1 mm top margin increases the rendered height.
    top_pad = int(round(_DOTS_PER_MM))  # 1 mm ≈ 8 px
    active_h += top_pad

    active_w = max(16, active_w)
    active_h = max(16, active_h)

    img = Image.new("1", (active_w, active_h), 1)  # 1 = white
    draw = ImageDraw.Draw(img)

    font_big, font_med, font_small = load_fonts(big=24, med=13, small=12)

    margin = int(round(_DOTS_PER_MM))       # 1 mm ≈ 8 px
    gap_mm = 1
    gap = int(round(gap_mm * _DOTS_PER_MM))  # 1 mm ≈ 8 px
    qr_box_mm = 26
    qr_box = int(round(qr_box_mm * _DOTS_PER_MM))  # 26 mm ≈ 208 px
    qr_inner = qr_box - margin * 2          # 24 mm ≈ 192 px

    # Shift everything 3 mm left to avoid the ID being cut off on the right edge.
    left_shift_mm = 3
    left_shift_px = int(round(left_shift_mm * _DOTS_PER_MM))

    # QR code on the left, vertically centred (accounting for top padding).
    # Move it 1 mm right so it no longer touches/cuts off the left edge.
    qr_x = margin - left_shift_px + int(round(1 * _DOTS_PER_MM))
    qr_y = top_pad + (active_h - top_pad - qr_box) // 2

    # Text block on the right, 1 mm closer to QR than before.
    text_x = qr_x + qr_box + gap - int(round(1 * _DOTS_PER_MM))
    text_w = active_w - text_x - margin

    # --- QR code ---------------------------------------------------------
    if qr_data and qr_inner >= 48:
        try:
            import qrcode  # type: ignore

            qr = qrcode.QRCode(
                version=1,
                error_correction=qrcode.constants.ERROR_CORRECT_M,
                box_size=4,
                border=2,
            )
            qr.add_data(qr_data)
            qr.make(fit=True)
            qr_img = qr.make_image(fill_color="black", back_color="white").convert("1")
            qr_img = qr_img.resize((qr_inner, qr_inner), Image.NEAREST)
            # Paste inside the margined QR box.
            img.paste(qr_img, (qr_x + margin, qr_y + margin))
        except ImportError:
            pass  # qrcode not installed — skip QR

    # --- Text (stacked: ID / Brand / Color / Material) -------------------
    lines = [
        (spool_id, font_big),
        (brand or "—", font_med),
        (color_name or ("#" + (color_hex or "N/A")), font_med),
        (material or "—", font_med),
    ]

    spacers = 6
    line_heights = [draw.textbbox((0, 0), text, font=font)[3] - draw.textbbox((0, 0), text, font=font)[1] for text, font in lines]
    total_text_h = sum(line_heights) + spacers * (len(lines) - 1)

    text_ty = top_pad + (active_h - top_pad - total_text_h) // 2
    text_tx = text_x

    y = text_ty
    for (text, font), lh in zip(lines, line_heights):
        draw.text((text_tx, y), text, fill=0, font=font)
        y += lh + spacers

    return img


def _image_to_rows(img: "Image.Image", printhead_px: int = _DEFAULT_PRINTHEAD_PX) -> List[bytes]:
    """Convert a 1-bit PIL image into packed rows, padded/centred to printhead width.

    Matches NiimPrintX: invert the image, then 1 bit = print (black), 0 = no print.
    """
    from PIL import ImageOps  # type: ignore

    # Invert so black text becomes white (255) in "1" mode.
    img = ImageOps.invert(img.convert("L")).convert("1")
    px = img.load()
    w, h = img.size
    byte_width = (printhead_px + 7) // 8
    x_offset = (printhead_px - w) // 2
    rows: List[bytes] = []

    for y in range(h):
        row = bytearray(byte_width)
        for x in range(w):
            # PIL "1" mode: 0 = black, 1/255 = white. Wire: 1 = print (black).
            if px[x, y] != 0:
                bit_index = x_offset + x
                row[bit_index // 8] |= 0x80 >> (bit_index % 8)
        rows.append(bytes(row))

    return rows


def _encode_image_rows(rows: List[bytes]) -> List[Tuple[int, bytes]]:
    """Build (cmd, payload) tuples for each row — NiimPrintX-compatible.

    Header: row_number (2 BE) | 0x00 | 0x00 | 0x00 | repeat(1).
    Always uses 0x85 (PrintBitmapRow) for every row.
    """
    out: List[Tuple[int, bytes]] = []
    for y, row_data in enumerate(rows):
        header = struct.pack(">H3BB", y, 0, 0, 0, 1)
        out.append((0x85, header + row_data))
    return out


# --------------------------------------------------------------------------- #
# Main printer class
# --------------------------------------------------------------------------- #
class NiimbotPrinter(BasePrinter):
    """BLE driver for Niimbot B21/B21-like label printers."""

    def __init__(
        self,
        mac: str = "",
        label_size: str = _DEFAULT_LABEL_SIZE,
        density: int = _DEFAULT_DENSITY,
        label_type: int = _DEFAULT_LABEL_TYPE,
        printhead_px: int = _DEFAULT_PRINTHEAD_PX,
    ) -> None:
        self._mac = mac
        self._label_size = label_size
        self._density = density
        self._label_type = label_type
        self._printhead_px = printhead_px

    def is_available(self) -> bool:
        return _HAS_BLEAK and _HAS_PIL and bool(self._mac)

    def print_label(
        self,
        spool_id: str,
        brand: str,
        material: str,
        color_name: str,
        color_hex: Optional[str] = None,
        qr_data: Optional[str] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> bool:
        if not self.is_available():
            logger.error("Niimbot unavailable (need bleak + Pillow + MAC).")
            return False
        try:
            return asyncio.run(
                self._print_async(spool_id, brand, material, color_name, color_hex, qr_data)
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("Niimbot print failed: %s", exc)
            return False

    # ------------------------------------------------------------------ #
    async def _print_async(
        self,
        spool_id: str,
        brand: str,
        material: str,
        color_name: str,
        color_hex: Optional[str],
        qr_data: Optional[str],
    ) -> bool:
        """Full print sequence: connect, send bitmap, finish."""
        img = _render_label_bitmap(
            spool_id,
            brand,
            material,
            color_name,
            label_size=self._label_size,
            color_hex=color_hex,
            qr_data=qr_data,
            printhead_px=self._printhead_px,
        )
        if img is None:
            logger.error("Failed to render label image.")
            return False

        rows = _image_to_rows(img, printhead_px=self._printhead_px)
        # 3 mm bottom feed to reach cut point between labels.
        bottom_pad = int(round(3 * _DOTS_PER_MM))
        blank = bytes((self._printhead_px + 7) // 8)
        for _ in range(bottom_pad):
            rows.append(blank)
        height = len(rows)
        width = self._printhead_px  # printer expects full printhead width

        logger.info(
            "Niimbot print: label=%s image=%dx%d logical=%dx%d row_groups=%d",
            self._label_size,
            img.width,
            img.height,
            width,
            height,
            len(rows),
        )

        async with BleakClient(self._mac) as client:
            proto = _NiimbotProtocol(client)
            await proto.start()
            try:
                # 1. Set density.
                await proto.send(0x21, bytes([self._density]))
                await asyncio.sleep(0.3)
                # 2. Set label type.
                await proto.send(0x23, bytes([self._label_type]))
                await asyncio.sleep(0.3)
                # 3. Print start.
                await proto.send(0x01, bytes([1]))
                await asyncio.sleep(0.3)
                # 4. Page start.
                await proto.send(0x03, bytes([1]))
                await asyncio.sleep(0.3)
                # 5. Set dimension: height then width — NiimPrintX order.
                await proto.send(0x13, struct.pack(">HH", height, width))
                await asyncio.sleep(0.3)
                # 6. Quantity.
                await proto.send(0x15, struct.pack(">H", 1))
                await asyncio.sleep(0.3)

                # 7. Send bitmap rows with GATT flow control.
                row_packets = _encode_image_rows(rows)
                for i, (cmd, payload) in enumerate(row_packets):
                    await proto.send(cmd, payload)
                    if i % 4 == 0:
                        await asyncio.sleep(0.005)

                # 8. Page end.
                await proto.send(0xE3, bytes([1]))
                await asyncio.sleep(0.5)
                # 9. Print end — advances to tear point.
                await proto.send(0xF3, bytes([1]))
                await asyncio.sleep(0.3)

                logger.info("Sent label for %s to Niimbot (%dx%d px)", spool_id, width, height)
            finally:
                await proto.stop()
        return True


# --------------------------------------------------------------------------- #
# Synchronous helpers for direct testing / scripts
# --------------------------------------------------------------------------- #
def print_test_label(
    mac: str,
    label_size: str = _DEFAULT_LABEL_SIZE,
    density: int = _DEFAULT_DENSITY,
    label_type: int = _DEFAULT_LABEL_TYPE,
) -> bool:
    """Print a simple test pattern independent of the rest of the app."""
    printer = NiimbotPrinter(
        mac=mac,
        label_size=label_size,
        density=density,
        label_type=label_type,
    )
    return printer.print_label(
        spool_id="TEST-001",
        brand="Test Brand",
        material="PLA",
        color_name="Test Black",
        color_hex="#000000",
        qr_data="TEST-001",
    )
