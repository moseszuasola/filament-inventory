#!/usr/bin/env python3
"""Standalone test harness for the Niimbot BLE printer driver.

This script can print a test label without starting the full Flask app,
making it easy to debug hardware/protocol issues. Run:

    python3 tests/print_niimbot_test.py --mac <MAC> [--size 50x30|30x50]

Use --dry-run to render and encode the label without sending anything.
Use --no-poll to skip polling PrintEnd (some firmwares respond differently).
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# Make the project root importable.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

from hardware.niimbot_printer import print_test_label  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Print a test label on a Niimbot B21 printer.")
    parser.add_argument("--mac", default="", help="BLE MAC address or UUID of the printer.")
    parser.add_argument(
        "--size",
        default="50x30",
        choices=["50x30", "30x50"],
        help="Label size in mm (width x height). Default: 50x30 landscape.",
    )
    parser.add_argument("--density", type=int, default=3, choices=range(1, 6), help="Print density 1-5.")
    parser.add_argument("--dry-run", action="store_true", help="Render only; do not connect or print.")
    parser.add_argument("--label-type", type=int, default=1, help="Niimbot label type ID (default 1 = gaps).")
    parser.add_argument("--probe", action="store_true", help="Probe BLE responses and exit without printing.")
    parser.add_argument("--fill", action="store_true", help="Print a solid test pattern (full-width black bar).")
    args = parser.parse_args()

    if args.probe:
        from hardware.niimbot_printer import _build_packet
        import asyncio
        from bleak import BleakClient

        CHAR = "bef8d6c9-9c21-4c9e-b632-bd58c1009f9f"

        async def probe():
            async with BleakClient(args.mac) as client:
                print("connected", client.is_connected)
                all_data = []
                def verbose_handler(sender, data):
                    d = bytes(data) if data else b""
                    all_data.append(d)
                    print(f"NOTIFY from {sender}: len={len(d)} hex={d.hex() or '(empty)'}")
                await client.start_notify(CHAR, verbose_handler)
                await asyncio.sleep(0.5)
                for name, pkt in [
                    ("connect no-prefix", _build_packet(0xC1, bytes([1]))),
                    ("connect with-prefix", bytes([0x03]) + _build_packet(0xC1, bytes([1]))),
                    ("heartbeat", _build_packet(0xDC, bytes([1]))),
                    ("print status", _build_packet(0xA3, bytes([1]))),
                    ("printer info model", _build_packet(0x40, bytes([8]))),
                ]:
                    print("sending", name, ":", pkt.hex())
                    await client.write_gatt_char(CHAR, pkt, response=False)
                    await asyncio.sleep(1.5)
                print("done probing, total notifications:", len(all_data))

        asyncio.run(probe())
        return 0

    if args.dry_run:
        from hardware.niimbot_printer import _render_label_bitmap, _image_to_rows, _encode_image_rows

        img = _render_label_bitmap(
            "TEST-001",
            "Polymaker",
            "PLA",
            "Matte Black",
            label_size=args.size,
            qr_data="TEST-001",
        )
        rows = _image_to_rows(img)
        row_packets = _encode_image_rows(rows)
        print(f"Rendered {args.size} label: {img.size} logical {img.width}x{len(rows)}")
        print(f"Row groups: {len(row_packets)}")
        # Save preview PNG.
        preview_path = Path("/tmp/niimbot_test_preview.png")
        img.save(preview_path)
        print(f"Preview saved to {preview_path}")
        # Show first few non-void packets.
        shown = 0
        for cmd, payload in row_packets:
            if cmd != 0x84 and shown < 3:
                print(f"  cmd=0x{cmd:02X} row={len(rows) if shown == 0 else '...'} pkt_len={len(payload)}")
                shown += 1
        return 0

    if args.fill:
        import asyncio
        from bleak import BleakClient
        from hardware.niimbot_printer import _build_packet, _render_label_bitmap, _image_to_rows, _encode_image_rows
        import struct

        CHAR = "bef8d6c9-9c21-4c9e-b632-bd58c1009f9f"
        width = 384
        height = 150

        # Render actual label image
        img = _render_label_bitmap(
            "TEST-001", "Polymaker", "PLA", "Matte Black",
            label_size=args.size, qr_data="TEST-001", printhead_px=width,
        )
        rows = _image_to_rows(img, printhead_px=width)
        row_packets = _encode_image_rows(rows)
        logger_i = logging.getLogger("fill")
        logger_i.info("Label image: %dx%d rows=%d", img.width, img.height, len(row_packets))

        async def fill():
            async with BleakClient(args.mac) as client:
                def notify(sender, data):
                    pass
                await client.start_notify(CHAR, notify)
                await asyncio.sleep(0.3)

                async def cmd(code, data=b""):
                    pkt = _build_packet(code, data)
                    await client.write_gatt_char(CHAR, pkt, response=True)
                    await asyncio.sleep(0.3)

                await cmd(0x21, bytes([args.density]))
                await cmd(0x23, bytes([args.label_type]))
                await cmd(0x01, bytes([1]))
                await cmd(0x03, bytes([1]))
                await cmd(0x13, struct.pack(">HH", len(rows), width))
                await cmd(0x15, struct.pack(">H", 1))

                for i, (cmd, payload) in enumerate(row_packets):
                    pkt = _build_packet(cmd, payload)
                    await client.write_gatt_char(CHAR, pkt, response=True)
                    if i % 4 == 0:
                        await asyncio.sleep(0.005)

                await cmd(0xE3, bytes([1]))
                await asyncio.sleep(0.3)
                await cmd(0xF3, bytes([1]))
                await asyncio.sleep(0.5)
                logger_i.info("Label image sent.")

        asyncio.run(fill())
        return 0

    ok = print_test_label(
        mac=args.mac,
        label_size=args.size,
        density=args.density,
        label_type=args.label_type,
    )
    if ok:
        print("Test label printed successfully.")
        return 0
    print("Test label failed. Check logs above.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
