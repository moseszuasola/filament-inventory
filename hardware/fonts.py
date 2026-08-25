"""Cross-platform font loader for PIL label rendering.

Centralises font discovery so both ImagePrinter and NiimbotPrinter can share
the same fallback logic without duplicating paths.
"""

from __future__ import annotations

import os
from typing import Optional, Tuple

try:
    from PIL import ImageFont  # type: ignore

    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False


# Pairs: (bold, regular)
_FONT_CANDIDATES = [
    ("Arial Bold.ttf", "Arial.ttf"),
    ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf"),
    ("NotoSans-Bold.ttf", "NotoSans-Regular.ttf"),
    ("LiberationSans-Bold.ttf", "LiberationSans-Regular.ttf"),
    ("FreeSansBold.ttf", "FreeSans.ttf"),
    ("Verdana Bold.ttf", "Verdana.ttf"),
]

_SEARCH_DIRS = [
    "/System/Library/Fonts",
    "/System/Library/Fonts/Supplemental",
    "/Library/Fonts",
    os.path.expanduser("~/Library/Fonts"),
    "/usr/share/fonts",
    "/usr/local/share/fonts",
    "/usr/share/fonts/truetype",
    "C:\\Windows\\Fonts",
]


def _find_font(name: str) -> Optional[str]:
    for d in _SEARCH_DIRS:
        if not os.path.isdir(d):
            continue
        path = os.path.join(d, name)
        if os.path.isfile(path):
            return path
        # Fonts on Linux are often nested in subdirectories.
        try:
            for root, _, files in os.walk(d):
                if name in files:
                    return os.path.join(root, name)
        except OSError:
            continue
    return None


def load_fonts(
    big: int = 24,
    med: int = 13,
    small: int = 12,
) -> Tuple[ImageFont.FreeTypeFont, ImageFont.FreeTypeFont, ImageFont.FreeTypeFont]:
    """Return three PIL fonts (big, medium, small) best-effort cross-platform."""
    if not _HAS_PIL:
        raise ImportError("Pillow is required for font loading")

    fallback = ImageFont.load_default()
    fonts: list[ImageFont.FreeTypeFont] = [fallback, fallback, fallback]

    for bold_name, regular_name in _FONT_CANDIDATES:
        bold_path = _find_font(bold_name)
        regular_path = _find_font(regular_name)
        if bold_path and regular_path:
            try:
                fonts[0] = ImageFont.truetype(bold_path, big)
                fonts[1] = ImageFont.truetype(bold_path, med)
                fonts[2] = ImageFont.truetype(regular_path, small)
                return (fonts[0], fonts[1], fonts[2])
            except OSError:
                continue

    return (fonts[0], fonts[1], fonts[2])
