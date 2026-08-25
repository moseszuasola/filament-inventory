"""Abstract printer interface (Strategy Pattern).

Every label-printer driver implements this. The app never knows which
hardware is connected — it just calls `printer.print_label(payload)`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional


class BasePrinter(ABC):
    """Contract for a label printer."""

    @abstractmethod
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
        """Render and send a label to the printer. Return True on success."""
        ...

    def print_blank_label(self, spool_id: str) -> bool:
        """Print a minimal ID+QR label for a pending spool.

        Defaults to using print_label with empty metadata. Subclasses may
        override for a more compact layout.
        """
        from hardware.qr_payload import build_qr_payload
        return self.print_label(
            spool_id=spool_id,
            brand="",
            material="",
            color_name=spool_id,
            qr_data=build_qr_payload({"spool_id": spool_id}),
        )

    def print_shelf_label(self, location: str, qr_data: Optional[str] = None) -> bool:
        """Print a shelf/bin location label.

        Default implementation uses the regular label renderer with the location
        as the main identifier. Subclasses may override for a more compact layout.
        """
        return self.print_label(
            spool_id=location,
            brand="",
            material="",
            color_name="Location",
            qr_data=qr_data or location,
        )

    @abstractmethod
    def is_available(self) -> bool:
        """True if the printer hardware/driver is reachable."""
        ...