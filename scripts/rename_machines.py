#!/usr/bin/env python3
"""Rename Bambu A1 printers to Office and Sala."""
import os
import sys

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_DIR)

from database.sqlite_repository import SQLiteRepository

def main():
    db_path = os.path.join(PROJECT_DIR, "filament_inventory.db")
    repo = SQLiteRepository(path=db_path)
    repo.connect()

    machines = repo.list_machines()
    a1s = [m for m in machines if m["model"] == "A1" and m["brand"] == "Bambu Lab"]
    a1s.sort(key=lambda x: x["machine_id"])

    if len(a1s) >= 1:
        repo.update_machine(a1s[0]["machine_id"], {"name": "Office"})
        print(f"Renamed machine {a1s[0]['machine_id']} to 'Office'")
    if len(a1s) >= 2:
        repo.update_machine(a1s[1]["machine_id"], {"name": "Sala"})
        print(f"Renamed machine {a1s[1]['machine_id']} to 'Sala'")

    print("Done.")

if __name__ == "__main__":
    main()
