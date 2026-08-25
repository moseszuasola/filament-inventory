"""SQLite implementation of the BaseRepository contract.

Uses Python's built-in sqlite3 — no ORM, no external deps. The schema follows
the blueprint's 3NF design exactly.
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

from config import DATABASE_PATH
from database.base_repository import BaseRepository

# --------------------------------------------------------------------------- #
# Schema DDL — kept here so the concrete backend owns its own SQL
# --------------------------------------------------------------------------- #
_SCHEMA = """
CREATE TABLE IF NOT EXISTS spools (
    spool_id              TEXT PRIMARY KEY,
    brand                 TEXT NOT NULL,
    material              TEXT NOT NULL,
    color_name            TEXT NOT NULL,
    color_hex             TEXT,
    filament_kind         TEXT DEFAULT 'Standard',
    product_line          TEXT,
    initial_net_weight_g  REAL NOT NULL,
    empty_spool_weight_g  REAL NOT NULL DEFAULT 200.0,
    current_net_weight_g  REAL NOT NULL,
    location              TEXT DEFAULT 'Shelf',
    print_setting_id      INTEGER,
    status                TEXT DEFAULT 'active',
    created_at            DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (print_setting_id) REFERENCES print_settings (id)
        ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS print_settings (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    preset_name         TEXT UNIQUE NOT NULL,
    nozzle_temp_c       INTEGER NOT NULL,
    bed_temp_c          INTEGER NOT NULL,
    fan_speed_pct       INTEGER DEFAULT 100,
    print_speed_mm_s    INTEGER,
    notes               TEXT
);

CREATE TABLE IF NOT EXISTS weight_logs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    spool_id      TEXT NOT NULL,
    weight_used_g REAL NOT NULL,
    project_name  TEXT,
    logged_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (spool_id) REFERENCES spools (spool_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_spools_status        ON spools (status);
CREATE INDEX IF NOT EXISTS idx_weight_logs_spool    ON weight_logs (spool_id);
CREATE INDEX IF NOT EXISTS idx_weight_logs_time     ON weight_logs (logged_at);
"""


class SQLiteRepository(BaseRepository):
    """Concrete repository backed by a local SQLite file."""

    # Whitelisted column names for dynamic UPDATE statements.
    _SPOOL_COLUMNS = frozenset({
        "brand", "material", "color_name", "color_hex", "filament_kind",
        "product_line", "initial_net_weight_g", "empty_spool_weight_g",
        "current_net_weight_g", "location", "print_setting_id", "status", "qty", "purchase_price",
        "home_location", "home_shelf_id",
    })
    _PRESET_COLUMNS = frozenset({
        "preset_name", "nozzle_temp_c", "bed_temp_c",
        "fan_speed_pct", "print_speed_mm_s", "notes",
    })

    def __init__(self, path: Any = DATABASE_PATH) -> None:
        self._path = str(path)
        self._local = threading.local()

    # ------------------------------------------------------------------ #
    # Lifecycle — per-thread connections for thread safety
    # ------------------------------------------------------------------ #
    @property
    def _conn(self) -> Optional[sqlite3.Connection]:
        return getattr(self._local, "conn", None)

    def connect(self) -> None:
        if self._conn is not None:
            self._conn.close()
        conn = sqlite3.connect(self._path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        # WAL mode for crash safety (write-ahead logging)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys = ON;")
        self._local.conn = conn

    def disconnect(self) -> None:
        conn = self._conn
        if conn:
            conn.close()
            self._local.conn = None

    def initialise(self) -> None:
        self._assert_connected()
        self._conn.executescript(_SCHEMA)
        self._conn.commit()
        # Run migrations to mark/upgrade schema version
        from database.migrations import run_migrations
        run_migrations(self._conn)

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    def _assert_connected(self) -> None:
        if self._conn is None:
            self.connect()

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
        return dict(row)

    # ------------------------------------------------------------------ #
    # Spools
    # ------------------------------------------------------------------ #
    def add_spool(self, spool: Dict[str, Any]) -> str:
        self._assert_connected()
        try:
            self._conn.execute(
                """
                INSERT INTO spools
                    (spool_id, brand, material, color_name, color_hex, filament_kind,
                     product_line, initial_net_weight_g, empty_spool_weight_g,
                     current_net_weight_g, location, print_setting_id, status, qty, purchase_price)
                VALUES
                    (:spool_id, :brand, :material, :color_name, :color_hex, :filament_kind,
                     :product_line, :initial_net_weight_g, :empty_spool_weight_g,
                     :current_net_weight_g, :location, :print_setting_id, :status, :qty, :purchase_price)
                """,
                {
                    "spool_id": spool["spool_id"],
                    "brand": spool["brand"],
                    "material": spool["material"],
                    "color_name": spool["color_name"],
                    "color_hex": spool.get("color_hex"),
                    "filament_kind": spool.get("filament_kind", "Standard"),
                    "product_line": spool.get("product_line"),
                    "initial_net_weight_g": spool["initial_net_weight_g"],
                    "empty_spool_weight_g": spool.get("empty_spool_weight_g", 200.0),
                    "current_net_weight_g": spool["current_net_weight_g"],
                    "location": spool.get("location", "Shelf"),
                    "print_setting_id": spool.get("print_setting_id"),
                    "status": spool.get("status", "active"),
                    "qty": spool.get("qty", 1),
                    "purchase_price": spool.get("purchase_price"),
                },
            )
            self._conn.commit()
        except sqlite3.IntegrityError:
            # Spool already exists; try updating it instead (promotion path).
            safe = {k: v for k, v in spool.items() if k in self._SPOOL_COLUMNS and k != "spool_id"}
            if safe:
                cols = ", ".join(f"{k} = ?" for k in safe)
                vals = list(safe.values()) + [spool["spool_id"]]
                self._conn.execute(
                    f"UPDATE spools SET {cols} WHERE spool_id = ?", vals
                )
                self._conn.commit()
        return spool["spool_id"]

    def get_spool(self, spool_id: str) -> Optional[Dict[str, Any]]:
        self._assert_connected()
        row = self._conn.execute(
            "SELECT * FROM spools WHERE spool_id = ?", (spool_id,)
        ).fetchone()
        return self._row_to_dict(row) if row else None

    def list_spools(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        self._assert_connected()
        if status:
            cur = self._conn.execute(
                "SELECT * FROM spools WHERE status = ? ORDER BY created_at DESC",
                (status,),
            )
        else:
            cur = self._conn.execute(
                "SELECT * FROM spools ORDER BY created_at DESC"
            )
        return [self._row_to_dict(r) for r in cur.fetchall()]

    def update_spool(self, spool_id: str, fields: Dict[str, Any]) -> bool:
        if not fields:
            return False
        self._assert_connected()
        safe = {k: v for k, v in fields.items() if k in self._SPOOL_COLUMNS}
        if not safe:
            return False
        cols = ", ".join(f"{k} = ?" for k in safe)
        vals = list(safe.values()) + [spool_id]
        cur = self._conn.execute(
            f"UPDATE spools SET {cols} WHERE spool_id = ?", vals
        )
        self._conn.commit()
        return cur.rowcount > 0

    def delete_spool(self, spool_id: str) -> bool:
        """Soft-delete: mark as 'archived' to preserve audit history."""
        self._assert_connected()
        cur = self._conn.execute(
            "UPDATE spools SET status = 'archived' WHERE spool_id = ? AND status != 'archived'",
            (spool_id,),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def permanently_delete_spool(self, spool_id: str) -> bool:
        """Permanently delete an archived spool and its weight logs."""
        self._assert_connected()
        with self.transaction():
            self._conn.execute(
                "DELETE FROM weight_logs WHERE spool_id = ?", (spool_id,)
            )
            cur = self._conn.execute(
                "DELETE FROM spools WHERE spool_id = ? AND status = 'archived'",
                (spool_id,),
            )
        return cur.rowcount > 0

    # ------------------------------------------------------------------ #
    # Print settings
    # ------------------------------------------------------------------ #
    def add_preset(self, preset: Dict[str, Any]) -> int:
        self._assert_connected()
        cur = self._conn.execute(
            """
            INSERT INTO print_settings
                (preset_name, nozzle_temp_c, bed_temp_c,
                 fan_speed_pct, print_speed_mm_s, notes)
            VALUES
                (:preset_name, :nozzle_temp_c, :bed_temp_c,
                 :fan_speed_pct, :print_speed_mm_s, :notes)
            """,
            {
                "preset_name": preset["preset_name"],
                "nozzle_temp_c": preset["nozzle_temp_c"],
                "bed_temp_c": preset["bed_temp_c"],
                "fan_speed_pct": preset.get("fan_speed_pct", 100),
                "print_speed_mm_s": preset.get("print_speed_mm_s"),
                "notes": preset.get("notes"),
            },
        )
        self._conn.commit()
        return cur.lastrowid

    def get_preset(self, preset_id: int) -> Optional[Dict[str, Any]]:
        self._assert_connected()
        row = self._conn.execute(
            "SELECT * FROM print_settings WHERE id = ?", (preset_id,)
        ).fetchone()
        return self._row_to_dict(row) if row else None

    def list_presets(self) -> List[Dict[str, Any]]:
        self._assert_connected()
        cur = self._conn.execute("SELECT * FROM print_settings ORDER BY id")
        return [self._row_to_dict(r) for r in cur.fetchall()]

    def update_preset(self, preset_id: int, fields: Dict[str, Any]) -> bool:
        if not fields:
            return False
        self._assert_connected()
        safe = {k: v for k, v in fields.items() if k in self._PRESET_COLUMNS}
        if not safe:
            return False
        cols = ", ".join(f"{k} = ?" for k in safe)
        vals = list(safe.values()) + [preset_id]
        cur = self._conn.execute(
            f"UPDATE print_settings SET {cols} WHERE id = ?", vals
        )
        self._conn.commit()
        return cur.rowcount > 0

    def delete_preset(self, preset_id: int) -> bool:
        self._assert_connected()
        cur = self._conn.execute(
            "DELETE FROM print_settings WHERE id = ?", (preset_id,)
        )
        self._conn.commit()
        return cur.rowcount > 0

    # ------------------------------------------------------------------ #
    # Weight logs
    # ------------------------------------------------------------------ #
    def add_weight_log(self, entry: Dict[str, Any]) -> int:
        self._assert_connected()
        cur = self._conn.execute(
            """
            INSERT INTO weight_logs (spool_id, weight_used_g, project_name)
            VALUES (:spool_id, :weight_used_g, :project_name)
            """,
            {
                "spool_id": entry["spool_id"],
                "weight_used_g": entry["weight_used_g"],
                "project_name": entry.get("project_name"),
            },
        )
        self._conn.commit()
        return cur.lastrowid

    def list_weight_logs(self, spool_id: Optional[str] = None) -> List[Dict[str, Any]]:
        self._assert_connected()
        if spool_id:
            cur = self._conn.execute(
                "SELECT * FROM weight_logs WHERE spool_id = ? ORDER BY logged_at DESC",
                (spool_id,),
            )
        else:
            cur = self._conn.execute(
                "SELECT * FROM weight_logs ORDER BY logged_at DESC"
            )
        return [self._row_to_dict(r) for r in cur.fetchall()]

    # ------------------------------------------------------------------ #
    # Pending spools (pre-printed labels awaiting AI scan)
    # ------------------------------------------------------------------ #
    def add_pending_spool(
        self, spool_id: str, source: str = "preprint"
    ) -> bool:
        self._assert_connected()
        try:
            self._conn.execute(
                "INSERT INTO pending_spools (spool_id, source) VALUES (?, ?)",
                (spool_id, source),
            )
            self._conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def get_pending_spool(self, spool_id: str) -> Optional[Dict[str, Any]]:
        self._assert_connected()
        row = self._conn.execute(
            "SELECT * FROM pending_spools WHERE spool_id = ?", (spool_id,)
        ).fetchone()
        return self._row_to_dict(row) if row else None

    def list_pending_spools(self) -> List[Dict[str, Any]]:
        self._assert_connected()
        cur = self._conn.execute(
            "SELECT * FROM pending_spools ORDER BY created_at DESC"
        )
        return [self._row_to_dict(r) for r in cur.fetchall()]

    def delete_pending_spool(self, spool_id: str) -> bool:
        self._assert_connected()
        cur = self._conn.execute(
            "DELETE FROM pending_spools WHERE spool_id = ?", (spool_id,)
        )
        self._conn.commit()
        return cur.rowcount > 0

    def promote_pending_spool(
        self, spool_id: str, spool: Dict[str, Any]
    ) -> bool:
        """Move a pending record into real spools atomically."""
        self._assert_connected()
        if not self.get_pending_spool(spool_id):
            return False
        with self.transaction():
            self.add_spool(spool)
            self.delete_pending_spool(spool_id)
        return True

    # ------------------------------------------------------------------ #
    # Shelves
    # ------------------------------------------------------------------ #
    _SHELF_COLUMNS = frozenset({"name", "description"})

    def add_shelf(self, shelf: Dict[str, Any]) -> int:
        self._assert_connected()
        try:
            cur = self._conn.execute(
                "INSERT INTO shelves (name, description) VALUES (:name, :description)",
                {"name": shelf["name"], "description": shelf.get("description")},
            )
            self._conn.commit()
            return cur.lastrowid
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Shelf name '{shelf['name']}' already exists") from exc

    def get_shelf(self, shelf_id: int) -> Optional[Dict[str, Any]]:
        self._assert_connected()
        row = self._conn.execute(
            "SELECT * FROM shelves WHERE shelf_id = ?", (shelf_id,)
        ).fetchone()
        return self._row_to_dict(row) if row else None

    def get_shelf_by_name(self, name: str) -> Optional[Dict[str, Any]]:
        self._assert_connected()
        row = self._conn.execute(
            "SELECT * FROM shelves WHERE name = ? COLLATE NOCASE", (name,)
        ).fetchone()
        return self._row_to_dict(row) if row else None

    def list_shelves(self) -> List[Dict[str, Any]]:
        self._assert_connected()
        cur = self._conn.execute("SELECT * FROM shelves ORDER BY name")
        return [self._row_to_dict(r) for r in cur.fetchall()]

    def update_shelf(self, shelf_id: int, fields: Dict[str, Any]) -> bool:
        if not fields:
            return False
        self._assert_connected()
        safe = {k: v for k, v in fields.items() if k in self._SHELF_COLUMNS}
        if not safe:
            return False
        cols = ", ".join(f"{k} = ?" for k in safe)
        vals = list(safe.values()) + [shelf_id]
        try:
            cur = self._conn.execute(
                f"UPDATE shelves SET {cols} WHERE shelf_id = ?", vals
            )
            self._conn.commit()
            return cur.rowcount > 0
        except sqlite3.IntegrityError as exc:
            raise ValueError("Shelf name already exists") from exc

    def delete_shelf(self, shelf_id: int) -> bool:
        self._assert_connected()
        cur = self._conn.execute(
            "DELETE FROM shelves WHERE shelf_id = ?", (shelf_id,)
        )
        self._conn.commit()
        return cur.rowcount > 0

    def add_spool_to_shelf(
        self,
        spool_id: str,
        shelf_id: int,
        *,
        row_ref: Optional[str] = None,
        slot_ref: Optional[str] = None,
        note: Optional[str] = None,
    ) -> bool:
        self._assert_connected()
        try:
            self._conn.execute(
                """
                INSERT INTO shelf_spools (shelf_id, spool_id, row_ref, slot_ref, note)
                VALUES (:shelf_id, :spool_id, :row_ref, :slot_ref, :note)
                ON CONFLICT(shelf_id, spool_id) DO UPDATE SET
                    row_ref = excluded.row_ref,
                    slot_ref = excluded.slot_ref,
                    note = excluded.note
                """,
                {
                    "shelf_id": shelf_id,
                    "spool_id": spool_id,
                    "row_ref": row_ref,
                    "slot_ref": slot_ref,
                    "note": note,
                },
            )
            self._conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def remove_spool_from_shelf(self, spool_id: str, shelf_id: int) -> bool:
        self._assert_connected()
        cur = self._conn.execute(
            "DELETE FROM shelf_spools WHERE spool_id = ? AND shelf_id = ?",
            (spool_id, shelf_id),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def list_shelf_spools(self, shelf_id: int) -> List[Dict[str, Any]]:
        self._assert_connected()
        cur = self._conn.execute(
            """
            SELECT s.*, ss.row_ref, ss.slot_ref, ss.note, ss.added_at
            FROM shelf_spools ss
            JOIN spools s ON s.spool_id = ss.spool_id
            WHERE ss.shelf_id = ?
            ORDER BY ss.row_ref, ss.slot_ref, s.spool_id
            """,
            (shelf_id,),
        )
        return [self._row_to_dict(r) for r in cur.fetchall()]

    def get_shelf_for_spool(self, spool_id: str) -> Optional[Dict[str, Any]]:
        self._assert_connected()
        row = self._conn.execute(
            """
            SELECT sh.*, ss.row_ref, ss.slot_ref
            FROM shelf_spools ss
            JOIN shelves sh ON sh.shelf_id = ss.shelf_id
            WHERE ss.spool_id = ?
            """,
            (spool_id,),
        ).fetchone()
        return self._row_to_dict(row) if row else None

    # ------------------------------------------------------------------ #
    # Invoices
    # ------------------------------------------------------------------ #
    def list_invoices(self) -> List[Dict[str, Any]]:
        self._assert_connected()
        cur = self._conn.execute(
            """SELECT * FROM invoices ORDER BY created_at DESC"""
        )
        return [self._row_to_dict(r) for r in cur.fetchall()]

    def get_invoice(self, invoice_id: int) -> Optional[Dict[str, Any]]:
        self._assert_connected()
        row = self._conn.execute(
            "SELECT * FROM invoices WHERE invoice_id = ?", (invoice_id,)
        ).fetchone()
        return self._row_to_dict(row) if row else None

    def list_invoice_items(self, invoice_id: int) -> List[Dict[str, Any]]:
        self._assert_connected()
        cur = self._conn.execute(
            """
            SELECT ii.*, s.brand, s.material, s.color_name, s.filament_kind, s.product_line
            FROM invoice_items ii
            LEFT JOIN spools s ON s.spool_id = ii.spool_id
            WHERE ii.invoice_id = ?
            ORDER BY ii.item_id
            """,
            (invoice_id,),
        )
        return [self._row_to_dict(r) for r in cur.fetchall()]

    def create_invoice(self, invoice: Dict[str, Any], items: List[Dict[str, Any]]) -> int:
        self._assert_connected()
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO invoices (
                    invoice_number, customer_name, customer_email, customer_address,
                    due_date, subtotal, markup_pct, markup_amount, total, status, notes
                ) VALUES (
                    :invoice_number, :customer_name, :customer_email, :customer_address,
                    :due_date, :subtotal, :markup_pct, :markup_amount, :total, :status, :notes
                )
                """,
                invoice,
            )
            invoice_id = cur.lastrowid
            for item in items:
                self._conn.execute(
                    """
                    INSERT INTO invoice_items (
                        invoice_id, spool_id, description, quantity, unit, amount
                    ) VALUES (
                        :invoice_id, :spool_id, :description, :quantity, :unit, :amount
                    )
                    """,
                    {**item, "invoice_id": invoice_id},
                )
            return invoice_id

    def delete_invoice(self, invoice_id: int) -> bool:
        self._assert_connected()
        cur = self._conn.execute(
            "DELETE FROM invoices WHERE invoice_id = ?", (invoice_id,)
        )
        self._conn.commit()
        return cur.rowcount > 0

    # ------------------------------------------------------------------ #
    # Products (print-job costing)
    # ------------------------------------------------------------------ #
    def list_products(self) -> List[Dict[str, Any]]:
        self._assert_connected()
        cur = self._conn.execute(
            "SELECT * FROM products ORDER BY created_at DESC"
        )
        return [self._row_to_dict(r) for r in cur.fetchall()]

    def get_product(self, product_id: int) -> Optional[Dict[str, Any]]:
        self._assert_connected()
        row = self._conn.execute(
            "SELECT * FROM products WHERE product_id = ?", (product_id,)
        ).fetchone()
        return self._row_to_dict(row) if row else None

    def get_product_materials(self, product_id: int) -> List[Dict[str, Any]]:
        self._assert_connected()
        cur = self._conn.execute(
            """
            SELECT pm.*, s.brand, s.material, s.color_name, s.filament_kind, s.product_line
            FROM product_materials pm
            JOIN spools s ON s.spool_id = pm.spool_id
            WHERE pm.product_id = ?
            ORDER BY pm.pm_id
            """,
            (product_id,),
        )
        return [self._row_to_dict(r) for r in cur.fetchall()]

    def create_product(
        self,
        product: Dict[str, Any],
        materials: List[Dict[str, Any]],
        extras: List[Dict[str, Any]],
    ) -> int:
        self._assert_connected()
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO products (
                    name, description, notes,
                    filament_margin, electricity_margin, electricity_rate,
                    filament_cost, electricity_cost, packaging_cost,
                    raw_material_cost, computed_cost, actual_cost,
                    platform_fee_percent, online_cost,
                    total_print_hours, total_grams
                ) VALUES (
                    :name, :description, :notes,
                    :filament_margin, :electricity_margin, :electricity_rate,
                    :filament_cost, :electricity_cost, :packaging_cost,
                    :raw_material_cost, :computed_cost, :actual_cost,
                    :platform_fee_percent, :online_cost,
                    :total_print_hours, :total_grams
                )
                """,
                product,
            )
            product_id = cur.lastrowid
            for m in materials:
                self._conn.execute(
                    """
                    INSERT INTO product_materials (product_id, spool_id, grams_used, print_hours)
                    VALUES (:product_id, :spool_id, :grams_used, :print_hours)
                    """,
                    {**m, "product_id": product_id},
                )
            for e in extras:
                self._conn.execute(
                    """
                    INSERT INTO product_extras (product_id, description, cost)
                    VALUES (:product_id, :description, :cost)
                    """,
                    {**e, "product_id": product_id},
                )
            return product_id

    def get_product_extras(self, product_id: int) -> List[Dict[str, Any]]:
        self._assert_connected()
        cur = self._conn.execute(
            "SELECT * FROM product_extras WHERE product_id = ? ORDER BY extra_id",
            (product_id,),
        )
        return [self._row_to_dict(r) for r in cur.fetchall()]

    def update_product(
        self,
        product_id: int,
        fields: Dict[str, Any],
        materials: Optional[List[Dict[str, Any]]] = None,
        extras: Optional[List[Dict[str, Any]]] = None,
    ) -> bool:
        self._assert_connected()
        allowed = {
            "name", "description", "notes", "filament_margin", "electricity_margin",
            "electricity_rate", "filament_cost", "electricity_cost",
            "packaging_cost", "raw_material_cost", "computed_cost",
            "actual_cost", "platform_fee_percent", "online_cost",
            "total_print_hours", "total_grams",
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        with self._conn:
            if updates:
                set_clause = ", ".join(f"{k} = :{k}" for k in updates)
                self._conn.execute(
                    f"UPDATE products SET {set_clause} WHERE product_id = :product_id",
                    {**updates, "product_id": product_id},
                )
            if materials is not None:
                self._conn.execute(
                    "DELETE FROM product_materials WHERE product_id = ?",
                    (product_id,),
                )
                for m in materials:
                    self._conn.execute(
                        """
                        INSERT INTO product_materials (product_id, spool_id, grams_used, print_hours)
                        VALUES (:product_id, :spool_id, :grams_used, :print_hours)
                        """,
                        {**m, "product_id": product_id},
                    )
            if extras is not None:
                self._conn.execute(
                    "DELETE FROM product_extras WHERE product_id = ?",
                    (product_id,),
                )
                for e in extras:
                    self._conn.execute(
                        """
                        INSERT INTO product_extras (product_id, description, cost)
                        VALUES (:product_id, :description, :cost)
                        """,
                        {**e, "product_id": product_id},
                    )
        return True

    def delete_product(self, product_id: int) -> bool:
        self._assert_connected()
        cur = self._conn.execute(
            "DELETE FROM products WHERE product_id = ?", (product_id,)
        )
        self._conn.commit()
        return cur.rowcount > 0

    # ------------------------------------------------------------------ #
    # Machines (printer spool tracking)
    # ------------------------------------------------------------------ #
    def list_machines(self) -> List[Dict[str, Any]]:
        self._assert_connected()
        cur = self._conn.execute(
            "SELECT * FROM machines ORDER BY machine_id"
        )
        return [self._row_to_dict(r) for r in cur.fetchall()]

    def get_machine(self, machine_id: int) -> Optional[Dict[str, Any]]:
        self._assert_connected()
        row = self._conn.execute(
            "SELECT * FROM machines WHERE machine_id = ?", (machine_id,)
        ).fetchone()
        return self._row_to_dict(row) if row else None

    def get_machine_slots(self, machine_id: int) -> List[Dict[str, Any]]:
        self._assert_connected()
        cur = self._conn.execute(
            """
            SELECT ms.*, s.brand, s.material, s.color_name, s.color_hex, s.filament_kind, s.product_line, s.current_net_weight_g, s.initial_net_weight_g, s.home_location, s.home_shelf_id
            FROM machine_slots ms
            LEFT JOIN spools s ON s.spool_id = ms.spool_id
            WHERE ms.machine_id = ?
            ORDER BY ms.slot_number
            """,
            (machine_id,),
        )
        return [self._row_to_dict(r) for r in cur.fetchall()]

    def create_machine(self, name: str, brand: str, model: str, slots: int) -> int:
        self._assert_connected()
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO machines (name, brand, model, slots) VALUES (?, ?, ?, ?)",
                (name, brand, model, slots),
            )
            machine_id = cur.lastrowid
            for i in range(1, slots + 1):
                self._conn.execute(
                    "INSERT INTO machine_slots (machine_id, slot_number) VALUES (?, ?)",
                    (machine_id, i),
                )
            return machine_id

    def update_machine(self, machine_id: int, fields: Dict[str, Any]) -> bool:
        self._assert_connected()
        allowed = {"name", "brand", "model", "slots"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            return False
        set_clause = ", ".join(f"{k} = :{k}" for k in updates)
        cur = self._conn.execute(
            f"UPDATE machines SET {set_clause} WHERE machine_id = :machine_id",
            {**updates, "machine_id": machine_id},
        )
        self._conn.commit()
        return cur.rowcount > 0

    def delete_machine(self, machine_id: int) -> bool:
        self._assert_connected()
        cur = self._conn.execute(
            "DELETE FROM machines WHERE machine_id = ?", (machine_id,)
        )
        self._conn.commit()
        return cur.rowcount > 0

    def assign_spool_to_slot(self, machine_id: int, slot_number: int, spool_id: Optional[str]) -> bool:
        self._assert_connected()
        cur = self._conn.execute(
            "UPDATE machine_slots SET spool_id = ? WHERE machine_id = ? AND slot_number = ?",
            (spool_id, machine_id, slot_number),
        )
        self._conn.commit()
        return cur.rowcount > 0

    # ------------------------------------------------------------------ #
    # Transactions
    # ------------------------------------------------------------------ #
    def transaction(self) -> Any:
        self._assert_connected()
        return self._conn