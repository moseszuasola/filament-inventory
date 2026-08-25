#!/usr/bin/env python3
import os
import sys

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
        is_polymaker = spool.get("brand") == "Polymaker"
        
        updates = {"purchase_price": 900.0}
        
        if is_polymaker:
            updates["initial_net_weight_g"] = 1000.0
            updates["current_net_weight_g"] = 1000.0
        
        repo.update_spool(spool_id, updates)
        updated += 1
        print(f"Updated {spool_id}: price=₱900.00", end="")
        if is_polymaker:
            print(" | weight reset to 1000g")
        else:
            print()
    
    print(f"\nDone. Updated {updated} spool(s).")

if __name__ == "__main__":
    main()
