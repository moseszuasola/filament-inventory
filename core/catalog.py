"""Brand catalog loader.

Reads `crawler/<brand>/catalog.json` files and exposes a unified lookup API.
Each catalog file is expected to contain:

{
  "brand": "Polymaker",
  "source": "https://shop.polymaker.com",
  "crawled_at": "...",
  "entry_count": N,
  "entries": [
    {
      "sku": "PA07031",
      "brand": "Polymaker",
      "product_line": "PolyLite",
      "material": "PLA",
      "filament_kind": "Standard",
      "color_name": "Dark Purple",
      "color_hex": "#581c87",
      "diameter_mm": 1.75,
      "weight_g": 1000,
      "initial_net_weight_g": 1000,
      "empty_spool_weight_g": null,
      "nozzle_temp_c": null,
      "bed_temp_c": null,
      "print_speed_mm_s": null,
      "source_url": "..."
    }
  ]
}

If no catalog exists for a brand, the app falls back to manual entry.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import BASE_DIR

logger = logging.getLogger(__name__)

_CRAWLER_DIR = BASE_DIR / "crawler"


def _catalog_path(brand: str) -> Path:
    # Normalize brand to lower-case directory name.
    brand_dir = brand.lower().replace(" ", "_").replace("™", "")
    return _CRAWLER_DIR / brand_dir / "catalog.json"


def _load_catalog_file(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to load catalog %s: %s", path, exc)
        return None


def list_catalogs() -> List[Dict[str, str]]:
    """Return all available brand catalogs."""
    catalogs: List[Dict[str, str]] = []
    if not _CRAWLER_DIR.exists():
        return catalogs
    for d in sorted(_CRAWLER_DIR.iterdir()):
        if d.is_dir():
            cat = _load_catalog_file(d / "catalog.json")
            if cat:
                catalogs.append({
                    "brand": cat.get("brand", d.name),
                    "source": cat.get("source", ""),
                    "count": str(cat.get("entry_count", 0)),
                    "crawled_at": cat.get("crawled_at", ""),
                })
    return catalogs


def get_catalog(brand: str) -> Optional[Dict[str, Any]]:
    """Load the full catalog for a brand."""
    return _load_catalog_file(_catalog_path(brand))


def lookup_sku(brand: str, sku: str) -> Optional[Dict[str, Any]]:
    """Find a single SKU entry in a brand catalog."""
    catalog = get_catalog(brand)
    if not catalog:
        return None
    for entry in catalog.get("entries", []):
        if entry.get("sku", "").strip().upper() == sku.strip().upper():
            return entry
    return None


def search_catalog(brand: str, query: str = "", limit: int = 50) -> List[Dict[str, Any]]:
    """Search a brand catalog by SKU, product line, material, or color."""
    catalog = get_catalog(brand)
    if not catalog:
        return []
    query = query.lower().strip()
    results: List[Dict[str, Any]] = []
    for entry in catalog.get("entries", []):
        if not query:
            results.append(entry)
        else:
            hay = " ".join(
                str(entry.get(k, ""))
                for k in ("sku", "product_line", "material", "color_name", "filament_kind")
            ).lower()
            if query in hay:
                results.append(entry)
        if len(results) >= limit:
            break
    return results
