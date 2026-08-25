#!/usr/bin/env python3
import os
import sys

# Add project root to path
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_DIR)

from database.sqlite_repository import SQLiteRepository

def main():
    db_path = os.path.join(PROJECT_DIR, "filament_inventory.db")
    repo = SQLiteRepository(path=db_path)
    
    spools = repo.list_spools(status="active")
    if not spools:
        print("No active spools found.")
        return
    
    updated = 0
    for spool in spools:
        spool_id = spool["spool_id"]
        repo.update_spool(spool_id, {"purchase_price": 1000.0})
        updated += 1
        print(f"Updated {spool_id}: purchase_price = ₱1000.00")
    
    print(f"\nDone. Updated {updated} spool(s).")

if __name__ == "__main__":
    main()
