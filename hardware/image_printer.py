"""Image-based label printer — renders a label as a PNG file.

This is the zero-hardware fallback: instead of sending to a physical
printer it draws a label image and saves it to disk (and optionally opens
it). Uses only Pillow if available, otherwise falls back to an SVG writer
that needs no external deps at all.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, Optional, Tuple

from hardware.base_printer import BasePrinter
from config import BASE_DIR
from hardware.fonts import load_fonts

logger = logging.getLogger(__name__)


def _xml_escape(value: str) -> str:
    """Escape text for safe inclusion inside SVG elements."""
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

try:
    from PIL import Image, ImageDraw, ImageFont  # type: ignore
    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False

_LABEL_DIR = BASE_DIR / "labels"
_LABEL_DIR.mkdir(exist_ok=True)


def _load_fonts(big_size: int = 28, small_size: int = 18) -> Tuple[ImageFont.FreeTypeFont, ImageFont.FreeTypeFont]:
    """Return two PIL fonts (big, small) best-effort cross-platform."""
    big, med, small = load_fonts(big=big_size, med=small_size, small=small_size)
    return (big, small)


class ImagePrinter(BasePrinter):
    """Renders a spool label to a PNG / SVG file."""

    def is_available(self) -> bool:
        # Always available — worst case we emit SVG.
        return True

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
        try:
            if _HAS_PIL:
                return self._render_png(
                    spool_id, brand, material, color_name, color_hex, qr_data
                )
            return self._render_svg(
                spool_id, brand, material, color_name, color_hex, qr_data
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("Image label render failed: %s", exc)
            return False

    # ------------------------------------------------------------------ #
    def _render_png(
        self,
        spool_id: str,
        brand: str,
        material: str,
        color_name: str,
        color_hex: Optional[str],
        qr_data: Optional[str],
    ) -> bool:
        # 50 mm wide × 30 mm tall at 8 px/mm = 400×240
        w, h = 400, 240
        img = Image.new("RGB", (w, h), "white")
        draw = ImageDraw.Draw(img)

        swatch = color_hex if color_hex and color_hex.startswith("#") else "#888888"
        draw.rectangle([0, 0, 12, h], fill=swatch)

        font_big, font_small = _load_fonts(big_size=28, small_size=18)

        y = 14
        gap = 8
        draw.text((24, y), spool_id, fill="black", font=font_big)
        y += 34 + gap
        draw.text((24, y), brand, fill="black", font=font_small)
        y += 22 + gap
        draw.text((24, y), color_name, fill="black", font=font_small)
        y += 22 + gap
        draw.text((24, y), material, fill="black", font=font_small)
        if qr_data:
            try:
                import qrcode  # type: ignore
                qr = qrcode.QRCode(
                    version=1, error_correction=qrcode.constants.ERROR_CORRECT_L,
                    box_size=3, border=1,
                )
                qr.add_data(qr_data)
                qr.make(fit=True)
                qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
                img.paste(qr_img, (212, 120))
            except ImportError:
                draw.text((200, 120), f"QR: {qr_data}", fill="gray", font=font_small)

        path = _LABEL_DIR / f"{spool_id}_{int(time.time())}.png"
        img.save(path)
        logger.info("Label image saved: %s", path)
        return True

    def _render_svg(
        self,
        spool_id: str,
        brand: str,
        material: str,
        color_name: str,
        color_hex: Optional[str],
        qr_data: Optional[str],
    ) -> bool:
        swatch = color_hex if color_hex and color_hex.startswith("#") else "#888888"
        qr_text = qr_data or spool_id
        svg = f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="400" height="240" viewBox="0 0 400 240">
  <rect width="400" height="240" fill="white"/>
  <rect x="0" y="0" width="12" height="240" fill="{_xml_escape(swatch)}"/>
  <text x="24" y="36" font-family="sans-serif" font-size="26" font-weight="bold">{_xml_escape(spool_id)}</text>
  <text x="24" y="74" font-family="sans-serif" font-size="18">{_xml_escape(brand)}</text>
  <text x="24" y="104" font-family="sans-serif" font-size="18">{_xml_escape(color_name)}</text>
  <text x="24" y="134" font-family="sans-serif" font-size="18">{_xml_escape(material)}</text>
  <text x="24" y="164" font-family="sans-serif" font-size="14" fill="gray">QR: {_xml_escape(qr_text)}</text>
</svg>"""
        path = _LABEL_DIR / f"{spool_id}_{int(time.time())}.svg"
        path.write_text(svg, encoding="utf-8")
        logger.info("Label SVG saved: %s", path)
        return True