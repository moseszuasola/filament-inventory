"""Abstract database interface (Repository Pattern).

Concrete implementations (e.g. SQLiteRepository) must subclass this so the
rest of the app is decoupled from the storage engine. Swapping SQLite for
Postgres later only means writing a new concrete class — nothing else changes.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional


class BaseRepository(ABC):
    """Contract every database backend must fulfil."""

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #
    @abstractmethod
    def connect(self) -> None: ...
    @abstractmethod
    def disconnect(self) -> None: ...
    @abstractmethod
    def initialise(self) -> None: ...

    # ------------------------------------------------------------------ #
    # Spools
    # ------------------------------------------------------------------ #
    @abstractmethod
    def add_spool(self, spool: Dict[str, Any]) -> str: ...
    @abstractmethod
    def get_spool(self, spool_id: str) -> Optional[Dict[str, Any]]: ...
    @abstractmethod
    def list_spools(self, status: Optional[str] = None) -> List[Dict[str, Any]]: ...
    @abstractmethod
    def update_spool(self, spool_id: str, fields: Dict[str, Any]) -> bool: ...
    @abstractmethod
    def delete_spool(self, spool_id: str) -> bool: ...
    @abstractmethod
    def permanently_delete_spool(self, spool_id: str) -> bool: ...

    # ------------------------------------------------------------------ #
    # Print settings
    # ------------------------------------------------------------------ #
    @abstractmethod
    def add_preset(self, preset: Dict[str, Any]) -> int: ...
    @abstractmethod
    def get_preset(self, preset_id: int) -> Optional[Dict[str, Any]]: ...
    @abstractmethod
    def list_presets(self) -> List[Dict[str, Any]]: ...
    @abstractmethod
    def update_preset(self, preset_id: int, fields: Dict[str, Any]) -> bool: ...
    @abstractmethod
    def delete_preset(self, preset_id: int) -> bool: ...

    # ------------------------------------------------------------------ #
    # Weight logs
    # ------------------------------------------------------------------ #
    @abstractmethod
    def add_weight_log(self, entry: Dict[str, Any]) -> int: ...
    @abstractmethod
    def list_weight_logs(self, spool_id: Optional[str] = None) -> List[Dict[str, Any]]: ...

    # ------------------------------------------------------------------ #
    # Pending spools (pre-printed labels awaiting AI scan)
    # ------------------------------------------------------------------ #
    @abstractmethod
    def add_pending_spool(self, spool_id: str, source: str = "preprint") -> bool: ...
    @abstractmethod
    def get_pending_spool(self, spool_id: str) -> Optional[Dict[str, Any]]: ...
    @abstractmethod
    def list_pending_spools(self) -> List[Dict[str, Any]]: ...
    @abstractmethod
    def delete_pending_spool(self, spool_id: str) -> bool: ...
    @abstractmethod
    def promote_pending_spool(self, spool_id: str, spool: Dict[str, Any]) -> bool: ...

    # ------------------------------------------------------------------ #
    # Shelves
    # ------------------------------------------------------------------ #
    @abstractmethod
    def add_shelf(self, shelf: Dict[str, Any]) -> int: ...
    @abstractmethod
    def get_shelf(self, shelf_id: int) -> Optional[Dict[str, Any]]: ...
    @abstractmethod
    def get_shelf_by_name(self, name: str) -> Optional[Dict[str, Any]]: ...
    @abstractmethod
    def list_shelves(self) -> List[Dict[str, Any]]: ...
    @abstractmethod
    def update_shelf(self, shelf_id: int, fields: Dict[str, Any]) -> bool: ...
    @abstractmethod
    def delete_shelf(self, shelf_id: int) -> bool: ...
    @abstractmethod
    def add_spool_to_shelf(self, spool_id: str, shelf_id: int, *, row_ref: Optional[str] = None, slot_ref: Optional[str] = None, note: Optional[str] = None) -> bool: ...
    @abstractmethod
    def remove_spool_from_shelf(self, spool_id: str, shelf_id: int) -> bool: ...
    @abstractmethod
    def list_shelf_spools(self, shelf_id: int) -> List[Dict[str, Any]]: ...
    @abstractmethod
    def get_shelf_for_spool(self, spool_id: str) -> Optional[Dict[str, Any]]: ...

    # ------------------------------------------------------------------ #
    # Transactions
    # ------------------------------------------------------------------ #
    @abstractmethod
    def transaction(self) -> Any: ...