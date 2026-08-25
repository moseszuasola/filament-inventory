"""Printer factory — returns the configured concrete printer.

Reads the chosen driver from runtime_settings (settings.json). If the
chosen printer is unavailable (no bleak, no MAC, no USB) we fall back to
ImagePrinter so the app never crashes.

Add a new printer driver in hardware/<name>_printer.py, then add it here.
"""

from __future__ import annotations

import logging

from hardware.base_printer import BasePrinter

logger = logging.getLogger(__name__)


def get_printer() -> BasePrinter:
    import runtime_settings as rs

    name = rs.get("printer_driver", "image").lower().strip()

    if name == "niimbot":
        from hardware.niimbot_printer import NiimbotPrinter
        printer = NiimbotPrinter(
            mac=rs.get("niimbot_mac", ""),
            label_size=rs.get("niimbot_label_size", "50x30"),
            density=rs.get("niimbot_density", 3),
        )
        if printer.is_available():
            return printer
        logger.warning("Niimbot printer unavailable; falling back to ImagePrinter.")
        from hardware.image_printer import ImagePrinter
        return ImagePrinter()

    if name == "image":
        from hardware.image_printer import ImagePrinter
        return ImagePrinter()

    if name == "none":
        from hardware.image_printer import ImagePrinter
        return ImagePrinter()

    logger.warning("Unknown printer_driver '%s'; falling back to ImagePrinter.", name)
    from hardware.image_printer import ImagePrinter
    return ImagePrinter()