#!/usr/bin/env python3
"""Seed default printers if none exist."""
import os
import sys

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_DIR)

from database.sqlite_repository import SQLiteRepository

def main():
    db_path = os.path.join(PROJECT_DIR, "filament_inventory.db")
    repo = SQLiteRepository(path=db_path)
    repo.connect()
    repo.initialise()

    existing = repo.list_machines()
    if existing:
        print(f"Already have {len(existing)} printer(s). Skipping seed.")
        return

    printers = [
        {"name": "Bambu A1 #1", "brand": "Bambu Lab", "model": "A1", "slots": 4},
        {"name": "Bambu A1 #2", "brand": "Bambu Lab", "model": "A1", "slots": 4},
        {"name": "Bambu A1 Mini", "brand": "Bambu Lab", "model": "A1 Mini", "slots": 4},
        {"name": "Creality K2 Plus", "brand": "Creality", "model": "K2 Plus", "slots": 4},
    ]
    for p in printers:
        mid = repo.create_machine(p["name"], p["brand"], p["model"], p["slots"])
        print(f"Created {mid}: {p['name']} ({p['brand']} {p['model']})")

    print("Done.")

if __name__ == "__main__":
    main()
