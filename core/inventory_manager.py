"""Spool & preset assignment logic.

This is the orchestration layer between the API (app.py) and the database
repository. It enforces business rules — e.g. auto-marking spools empty,
applying weight deductions atomically with an audit log entry.

It depends only on the BaseRepository contract, so any concrete DB backend
works without changes here.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from database.base_repository import BaseRepository
from core.weight_calculator import (
    apply_deduction,
    is_spool_empty,
    percent_remaining,
    remaining_from_gross,
    resolve_tare_weight,
)


@contextmanager
def _transaction(repo: BaseRepository):
    """Context manager wrapper around the repository transaction primitive."""
    conn = repo.transaction()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


class InventoryManager:
    """Coordinates spool lifecycle, weight deductions, and presets."""

    def __init__(self, repo: BaseRepository) -> None:
        self._repo = repo

    # ------------------------------------------------------------------ #
    # Spools
    # ------------------------------------------------------------------ #
    def create_spool(
        self,
        spool_id: str,
        brand: str,
        material: str,
        color_name: str,
        initial_net_weight_g: float,
        *,
        color_hex: Optional[str] = None,
        filament_kind: str = "Standard",
        product_line: Optional[str] = None,
        empty_spool_weight_g: Optional[float] = None,
        location: str = "Shelf",
        print_setting_id: Optional[int] = None,
        gross_weight_g: Optional[float] = None,
        purchase_price: Optional[float] = None,
        qty: int = 1,
    ) -> Dict[str, Any]:
        """Register a new spool.

        If `gross_weight_g` is given, current_net_weight is derived from it:
            remaining = gross − tare
        Otherwise the spool is assumed full, so current = initial.
        """
        tare = resolve_tare_weight(brand, empty_spool_weight_g)

        if gross_weight_g is not None:
            current_net = remaining_from_gross(gross_weight_g, tare)
        else:
            current_net = float(initial_net_weight_g)

        spool = {
            "spool_id": spool_id,
            "brand": brand,
            "material": material,
            "filament_kind": filament_kind,
            "color_name": color_name,
            "color_hex": color_hex,
            "product_line": product_line,
            "initial_net_weight_g": float(initial_net_weight_g),
            "empty_spool_weight_g": tare,
            "current_net_weight_g": current_net,
            "location": location,
            "print_setting_id": print_setting_id,
            "status": "active",
            "purchase_price": purchase_price,
            "qty": qty,
        }
        self._repo.add_spool(spool)
        return spool

    def get_spool(self, spool_id: str) -> Optional[Dict[str, Any]]:
        spool = self._repo.get_spool(spool_id)
        if spool:
            spool["percent_remaining"] = percent_remaining(
                spool["current_net_weight_g"], spool["initial_net_weight_g"]
            )
        return spool

    def list_spools(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        spools = self._repo.list_spools(status)
        for s in spools:
            s["percent_remaining"] = percent_remaining(
                s["current_net_weight_g"], s["initial_net_weight_g"]
            )
        return spools

    def update_spool(
        self, spool_id: str, fields: Dict[str, Any]
    ) -> bool:
        return self._repo.update_spool(spool_id, fields)

    def delete_spool(self, spool_id: str) -> bool:
        return self._repo.delete_spool(spool_id)

    def permanently_delete_spool(self, spool_id: str) -> bool:
        return self._repo.permanently_delete_spool(spool_id)

    def set_spool_location(self, spool_id: str, location: str) -> bool:
        return self._repo.update_spool(spool_id, {"location": location})

    def assign_preset(self, spool_id: str, preset_id: int) -> bool:
        return self._repo.update_spool(
            spool_id, {"print_setting_id": preset_id}
        )

    # ------------------------------------------------------------------ #
    # Pending spools (pre-printed labels awaiting AI scan)
    # ------------------------------------------------------------------ #
    def create_pending_spool(self, spool_id: str, source: str = "preprint") -> bool:
        """Reserve a spool ID so a label can be printed before data exists."""
        self._cleanup_stale_pending()
        return self._repo.add_pending_spool(spool_id, source)

    def _cleanup_stale_pending(self) -> None:
        """Delete pending IDs that were never filled within a reasonable window.

        Pre-printed labels are allowed to exist indefinitely because they are
        physical labels waiting to be scanned. Batch-created IDs that were never
        promoted are cleaned up after 24 hours to avoid orphan records.
        """
        for pending in self._repo.list_pending_spools():
            if pending.get("source") != "batch":
                continue
            created_at = pending.get("created_at")
            if not created_at:
                continue
            try:
                from datetime import datetime, timedelta, timezone
                created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
                if created.tzinfo is None:
                    created = created.replace(tzinfo=timezone.utc)
                if datetime.now(timezone.utc) - created > timedelta(hours=24):
                    self._repo.delete_pending_spool(pending["spool_id"])
            except Exception:
                pass

    def get_pending_spool(self, spool_id: str) -> Optional[Dict[str, Any]]:
        return self._repo.get_pending_spool(spool_id)

    def list_pending_spools(self) -> List[Dict[str, Any]]:
        return self._repo.list_pending_spools()

    def delete_pending_spool(self, spool_id: str) -> bool:
        return self._repo.delete_pending_spool(spool_id)

    def promote_pending_spool(
        self,
        spool_id: str,
        brand: str,
        material: str,
        color_name: str,
        initial_net_weight_g: float,
        *,
        color_hex: Optional[str] = None,
        filament_kind: str = "Standard",
        product_line: Optional[str] = None,
        empty_spool_weight_g: Optional[float] = None,
        location: str = "Shelf",
        print_setting_id: Optional[int] = None,
        gross_weight_g: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        """Promote a pending pre-printed spool to active after AI verification."""
        if not self._repo.get_pending_spool(spool_id):
            return None
        spool = self.create_spool(
            spool_id=spool_id,
            brand=brand,
            material=material,
            color_name=color_name,
            initial_net_weight_g=initial_net_weight_g,
            color_hex=color_hex,
            filament_kind=filament_kind,
            product_line=product_line,
            empty_spool_weight_g=empty_spool_weight_g,
            location=location,
            print_setting_id=print_setting_id,
            gross_weight_g=gross_weight_g,
        )
        self._repo.delete_pending_spool(spool_id)
        return spool

    # ------------------------------------------------------------------ #
    # Weight deductions  (atomic with audit log)
    # ------------------------------------------------------------------ #
    def log_print_usage(
        self,
        spool_id: str,
        weight_used_g: float,
        project_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Deduct weight from a spool and record an audit-log entry.

        Returns the updated spool record. Raises ValueError if the spool
        is missing or already empty.
        """
        spool = self._repo.get_spool(spool_id)
        if not spool:
            raise ValueError(f"Spool '{spool_id}' not found")
        if spool["status"] == "empty":
            raise ValueError(f"Spool '{spool_id}' is already empty")

        new_net = apply_deduction(spool["current_net_weight_g"], weight_used_g)

        with _transaction(self._repo):
            self._repo.add_weight_log(
                {
                    "spool_id": spool_id,
                    "weight_used_g": float(weight_used_g),
                    "project_name": project_name,
                }
            )
            updates: Dict[str, Any] = {"current_net_weight_g": new_net}
            if is_spool_empty(new_net):
                updates["status"] = "empty"
            self._repo.update_spool(spool_id, updates)

        updated = self._repo.get_spool(spool_id)
        if updated:
            updated["percent_remaining"] = percent_remaining(
                updated["current_net_weight_g"],
                updated["initial_net_weight_g"],
            )
        return updated

    def reweigh_spool(
        self,
        spool_id: str,
        new_gross_weight_g: float,
    ) -> Dict[str, Any]:
        """Recalculate remaining filament after a manual scale weighing."""
        spool = self._repo.get_spool(spool_id)
        if not spool:
            raise ValueError(f"Spool '{spool_id}' not found")

        new_net = remaining_from_gross(
            new_gross_weight_g, spool["empty_spool_weight_g"]
        )
        updates: Dict[str, Any] = {"current_net_weight_g": new_net}
        if is_spool_empty(new_net):
            updates["status"] = "empty"
        elif spool["status"] == "empty" and not is_spool_empty(new_net):
            updates["status"] = "active"
        self._repo.update_spool(spool_id, updates)
        updated = self._repo.get_spool(spool_id)
        if updated:
            updated["percent_remaining"] = percent_remaining(
                updated["current_net_weight_g"],
                updated["initial_net_weight_g"],
            )
        return updated

    # ------------------------------------------------------------------ #
    # Weight logs
    # ------------------------------------------------------------------ #
    def list_weight_logs(self, spool_id: Optional[str] = None) -> List[Dict[str, Any]]:
        return self._repo.list_weight_logs(spool_id)

    # ------------------------------------------------------------------ #
    # Presets
    # ------------------------------------------------------------------ #
    def create_preset(self, preset: Dict[str, Any]) -> int:
        return self._repo.add_preset(preset)

    def list_presets(self) -> List[Dict[str, Any]]:
        return self._repo.list_presets()

    def get_preset(self, preset_id: int) -> Optional[Dict[str, Any]]:
        return self._repo.get_preset(preset_id)

    def update_preset(self, preset_id: int, fields: Dict[str, Any]) -> bool:
        return self._repo.update_preset(preset_id, fields)

    def delete_preset(self, preset_id: int) -> bool:
        return self._repo.delete_preset(preset_id)

    # ------------------------------------------------------------------ #
    # Shelves
    # ------------------------------------------------------------------ #
    def create_shelf(self, shelf: Dict[str, Any]) -> int:
        return self._repo.add_shelf(shelf)

    def get_shelf(self, shelf_id: int) -> Optional[Dict[str, Any]]:
        return self._repo.get_shelf(shelf_id)

    def get_shelf_by_name(self, name: str) -> Optional[Dict[str, Any]]:
        return self._repo.get_shelf_by_name(name)

    def list_shelves(self) -> List[Dict[str, Any]]:
        return self._repo.list_shelves()

    def update_shelf(self, shelf_id: int, fields: Dict[str, Any]) -> bool:
        return self._repo.update_shelf(shelf_id, fields)

    def delete_shelf(self, shelf_id: int) -> bool:
        return self._repo.delete_shelf(shelf_id)

    def assign_spool_to_shelf(
        self,
        spool_id: str,
        shelf_id: int,
        *,
        row_ref: Optional[str] = None,
        slot_ref: Optional[str] = None,
        note: Optional[str] = None,
        update_location: bool = True,
    ) -> bool:
        """Place a spool on a shelf, optionally syncing its spools.location field."""
        if not self._repo.get_spool(spool_id):
            raise ValueError(f"Spool '{spool_id}' not found")
        shelf = self._repo.get_shelf(shelf_id)
        if not shelf:
            raise ValueError(f"Shelf {shelf_id} not found")
        ok = self._repo.add_spool_to_shelf(
            spool_id, shelf_id, row_ref=row_ref, slot_ref=slot_ref, note=note
        )
        if ok and update_location:
            position = " ".join(filter(None, [row_ref, slot_ref])).strip()
            location = f"{shelf['name']} {position}".strip() if position else shelf["name"]
            self._repo.update_spool(spool_id, {"location": location})
        return ok

    def remove_spool_from_shelf(
        self, spool_id: str, shelf_id: int, *, update_location: bool = True
    ) -> bool:
        ok = self._repo.remove_spool_from_shelf(spool_id, shelf_id)
        if ok and update_location:
            self._repo.update_spool(spool_id, {"location": "Shelf"})
        return ok

    def list_shelf_spools(self, shelf_id: int) -> List[Dict[str, Any]]:
        spools = self._repo.list_shelf_spools(shelf_id)
        for s in spools:
            s["percent_remaining"] = percent_remaining(
                s["current_net_weight_g"], s["initial_net_weight_g"]
            )
        return spools

    def get_shelf_for_spool(self, spool_id: str) -> Optional[Dict[str, Any]]:
        return self._repo.get_shelf_for_spool(spool_id)