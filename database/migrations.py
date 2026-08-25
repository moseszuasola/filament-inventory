"""Simple schema migration system using PRAGMA user_version.

Each migration is a function that takes a sqlite3.Connection. The system
checks the current user_version and runs all migrations up to the target
version in order. No down-migrations (we never roll back schema).

To add a new migration:
  1. Increment SCHEMA_VERSION.
  2. Add a function `_migrate_vN(conn)`.
  3. Register it in the _MIGRATIONS list.
"""

from __future__ import annotations

import logging
import sqlite3
from typing import Callable, List

logger = logging.getLogger(__name__)

# Current target schema version. Bump when adding migrations.
SCHEMA_VERSION = 13

# Each entry: (version, migration_function)
_MIGRATIONS: List[Callable[[sqlite3.Connection], None]] = []


def _migrate_v1(conn: sqlite3.Connection) -> None:
    """v1: initial schema (created by SQLiteRepository.initialise())."""
    pass


def _migrate_v2(conn: sqlite3.Connection) -> None:
    """v2: add filament_kind column to spools (idempotent)."""
    cur = conn.execute("PRAGMA table_info(spools)")
    cols = [row[1] for row in cur.fetchall()]
    if "filament_kind" not in cols:
        conn.execute("ALTER TABLE spools ADD COLUMN filament_kind TEXT DEFAULT 'Standard'")
        conn.commit()


def _migrate_v3(conn: sqlite3.Connection) -> None:
    """v3: add product_line column to spools (idempotent)."""
    cur = conn.execute("PRAGMA table_info(spools)")
    cols = [row[1] for row in cur.fetchall()]
    if "product_line" not in cols:
        conn.execute("ALTER TABLE spools ADD COLUMN product_line TEXT")
        conn.commit()


def _migrate_v4(conn: sqlite3.Connection) -> None:
    """v4: add pending_spools staging table for pre-printed labels."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS pending_spools (
            spool_id TEXT PRIMARY KEY,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            status TEXT DEFAULT 'pending'
        )
    """)
    conn.commit()


def _migrate_v5(conn: sqlite3.Connection) -> None:
    """v5: track which pending IDs are pre-printed vs batch-created."""
    cur = conn.execute("PRAGMA table_info(pending_spools)")
    cols = [row[1] for row in cur.fetchall()]
    if "source" not in cols:
        conn.execute("ALTER TABLE pending_spools ADD COLUMN source TEXT DEFAULT 'preprint'")
        conn.commit()


def _migrate_v6(conn: sqlite3.Connection) -> None:
    """v6: add shelves and shelf_spools tables for location management."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS shelves (
            shelf_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            description TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS shelf_spools (
            shelf_id INTEGER NOT NULL,
            spool_id TEXT NOT NULL,
            row_ref TEXT,
            slot_ref TEXT,
            note TEXT,
            added_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (shelf_id, spool_id),
            FOREIGN KEY (shelf_id) REFERENCES shelves(shelf_id) ON DELETE CASCADE,
            FOREIGN KEY (spool_id) REFERENCES spools(spool_id) ON DELETE CASCADE
        )
    """)
    conn.commit()


def _migrate_v7(conn: sqlite3.Connection) -> None:
    """v7: add invoices and invoice_items tables."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS invoices (
            invoice_id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_number TEXT UNIQUE NOT NULL,
            customer_name TEXT NOT NULL,
            customer_email TEXT,
            customer_address TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            due_date DATE,
            subtotal REAL NOT NULL DEFAULT 0,
            markup_pct REAL DEFAULT 0,
            markup_amount REAL DEFAULT 0,
            total REAL NOT NULL DEFAULT 0,
            status TEXT DEFAULT 'draft',
            notes TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS invoice_items (
            item_id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER NOT NULL,
            spool_id TEXT,
            description TEXT NOT NULL,
            quantity INTEGER NOT NULL DEFAULT 1,
            unit REAL NOT NULL DEFAULT 0,
            amount REAL NOT NULL DEFAULT 0,
            FOREIGN KEY (invoice_id) REFERENCES invoices(invoice_id) ON DELETE CASCADE,
            FOREIGN KEY (spool_id) REFERENCES spools(spool_id) ON DELETE SET NULL
        )
    """)
    conn.commit()


_MIGRATIONS.append(_migrate_v1)
_MIGRATIONS.append(_migrate_v2)
_MIGRATIONS.append(_migrate_v3)
_MIGRATIONS.append(_migrate_v4)
_MIGRATIONS.append(_migrate_v5)
_MIGRATIONS.append(_migrate_v6)
_MIGRATIONS.append(_migrate_v7)


def _migrate_v8(conn: sqlite3.Connection) -> None:
    """v8: add products + product_materials for print job costing."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS products (
            product_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            -- Margins / rates (stored per product so they are fixed at creation time)
            filament_margin REAL NOT NULL DEFAULT 2.0,
            electricity_margin REAL NOT NULL DEFAULT 1.5,
            electricity_rate REAL NOT NULL DEFAULT 15.0,
            -- Costs
            filament_cost REAL NOT NULL DEFAULT 0,
            electricity_cost REAL NOT NULL DEFAULT 0,
            packaging_cost REAL NOT NULL DEFAULT 0,
            raw_material_cost REAL NOT NULL DEFAULT 0,
            computed_cost REAL NOT NULL DEFAULT 0,
            actual_cost REAL,          -- user overrides
            -- Summary for invoice display
            total_print_hours REAL NOT NULL DEFAULT 0,
            total_grams REAL NOT NULL DEFAULT 0
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS product_materials (
            pm_id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            spool_id TEXT NOT NULL,
            grams_used REAL NOT NULL DEFAULT 0,
            print_hours REAL NOT NULL DEFAULT 0,
            FOREIGN KEY (product_id) REFERENCES products(product_id) ON DELETE CASCADE,
            FOREIGN KEY (spool_id) REFERENCES spools(spool_id) ON DELETE CASCADE
        )
    """)
    conn.commit()


_MIGRATIONS.append(_migrate_v8)


def _migrate_v9(conn: sqlite3.Connection) -> None:
    """v9: add product_extras for keychains, packaging, etc."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS product_extras (
            extra_id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            description TEXT NOT NULL,
            cost REAL NOT NULL DEFAULT 0,
            FOREIGN KEY (product_id) REFERENCES products(product_id) ON DELETE CASCADE
        )
    """)
    conn.commit()


_MIGRATIONS.append(_migrate_v9)


def _migrate_v10(conn: sqlite3.Connection) -> None:
    """v10: add machines and machine_slots for printer spool tracking."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS machines (
            machine_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            brand TEXT NOT NULL,
            model TEXT NOT NULL,
            slots INTEGER NOT NULL DEFAULT 4,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS machine_slots (
            machine_id INTEGER NOT NULL,
            slot_number INTEGER NOT NULL,
            spool_id TEXT,
            PRIMARY KEY (machine_id, slot_number),
            FOREIGN KEY (machine_id) REFERENCES machines(machine_id) ON DELETE CASCADE,
            FOREIGN KEY (spool_id) REFERENCES spools(spool_id) ON DELETE SET NULL
        )
    """)
    conn.commit()


_MIGRATIONS.append(_migrate_v10)


def _migrate_v11(conn: sqlite3.Connection) -> None:
    """v11: add home_location to spools for tracking where a spool belongs when it's loaded in a printer."""
    cur = conn.execute("PRAGMA table_info(spools)")
    cols = [row[1] for row in cur.fetchall()]
    if "home_location" not in cols:
        conn.execute("ALTER TABLE spools ADD COLUMN home_location TEXT")
    if "home_shelf_id" not in cols:
        conn.execute("ALTER TABLE spools ADD COLUMN home_shelf_id INTEGER")
    conn.commit()


_MIGRATIONS.append(_migrate_v11)


def _migrate_v12(conn: sqlite3.Connection) -> None:
    """v12: add platform_fee_percent and online_cost to products."""
    cur = conn.execute("PRAGMA table_info(products)")
    cols = [row[1] for row in cur.fetchall()]
    if "platform_fee_percent" not in cols:
        conn.execute("ALTER TABLE products ADD COLUMN platform_fee_percent REAL DEFAULT 0")
    if "online_cost" not in cols:
        conn.execute("ALTER TABLE products ADD COLUMN online_cost REAL")
    conn.commit()


_MIGRATIONS.append(_migrate_v12)


def _migrate_v13(conn: sqlite3.Connection) -> None:
    """v13: add notes column to products for per-product notes."""
    cur = conn.execute("PRAGMA table_info(products)")
    cols = [row[1] for row in cur.fetchall()]
    if "notes" not in cols:
        conn.execute("ALTER TABLE products ADD COLUMN notes TEXT")
    conn.commit()


_MIGRATIONS.append(_migrate_v13)


def run_migrations(conn: sqlite3.Connection) -> int:
    """Run all pending migrations. Returns the new user_version."""
    cur = conn.execute("PRAGMA user_version")
    current = cur.fetchone()[0]
    if current >= SCHEMA_VERSION:
        logger.debug("Schema up to date (v%d).", current)
        return current

    logger.info("Migrating schema v%d → v%d.", current, SCHEMA_VERSION)
    for i in range(current, SCHEMA_VERSION):
        if i < len(_MIGRATIONS):
            try:
                _MIGRATIONS[i](conn)
                conn.execute(f"PRAGMA user_version = {i + 1}")
                conn.commit()
                logger.info("  ✓ Applied migration v%d.", i + 1)
            except Exception as exc:  # noqa: BLE001
                logger.error("  ✗ Migration v%d failed: %s", i + 1, exc)
                raise
    return SCHEMA_VERSION