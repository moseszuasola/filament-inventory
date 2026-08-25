"""SUNLU catalog crawler.

Generates `crawler/sunlu/catalog.json` from store.sunlu.com Shopify products.json.
SUNLU sells filament via collection pages (Material + Color options), so this
extracts per-variant SKUs and maps options to material/color/weight.

Usage:
    python3 -m crawler.sunlu.crawl
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

ROOT = Path(__file__).parent
CATALOG_PATH = ROOT / "catalog.json"
SHOP_BASE = "https://store.sunlu.com"

# --------------------------------------------------------------------------- #
# HTTP helpers
# --------------------------------------------------------------------------- #
def _get(url: str) -> requests.Response:
    resp = requests.get(
        url,
        timeout=30,
        headers={"User-Agent": "Mozilla/5.0 (compatible; FilamentInventoryBot/1.0)"},
    )
    resp.raise_for_status()
    return resp


# --------------------------------------------------------------------------- #
# Field inference
# --------------------------------------------------------------------------- #
_MATERIAL_KEYWORDS = [
    ("PLA-CF", "PLA-CF"),
    ("PET-CF", "PET-CF"),
    ("PETG-CF", "PETG-CF"),
    ("PA12-CF", "PA (Nylon)"),
    ("PA-CF", "PA (Nylon)"),
    ("PC-ABS", "PC-ABS"),
    ("PC-PBT", "PC-PBT"),
    ("ABS-GF", "ABS"),
    ("ABS", "ABS"),
    ("ASA", "ASA"),
    ("PETG", "PETG"),
    ("PLA+", "PLA"),
    ("PLA", "PLA"),
    ("TPU", "TPU"),
    ("PA (Nylon)", "PA (Nylon)"),
    ("PA", "PA (Nylon)"),
    ("PC", "PC"),
    ("PVA", "PVA"),
    ("PPS", "PPS"),
]

_KIND_MAP = [
    (("MATTE", "MATTE PLA"), "Matte"),
    (("SILK", "SILK PLA"), "Silk"),
    (("GLOW", "GLOW IN THE DARK"), "Glow in the Dark"),
    (("WOOD", "WOOD PLA"), "Wood"),
    (("CARBON FIBER", "CARBON FIBRE", "CF"), "Carbon Fiber"),
    (("MARBLE", "MARBLE PLA"), "Marble"),
    (("GLITTER", "GLITTER PLA"), "Glitter"),
    (("TRANSLUCENT", "CLEAR", "TRANSPARENT"), "Transparent/Clear"),
    (("DUAL", "DUAL-COLOR"), "Dual-Color"),
    (("TEMPERATURE", "TEMP-CHANGE", "UV-CHANGE"), "Temperature-Change"),
    (("SANDSTONE",), "Sandstone"),
    (("FROSTED",), "Frosted"),
    (("METALLIC",), "Metallic"),
    (("RAINBOW", "MULTICOLOR"), "Rainbow/Multicolor"),
    (("REFILL",), "Standard"),
    (("HIGH SPEED", "HS"), "High Speed"),
]

_COLOR_HEX_MAP = {
    "black": "#1a1a1a",
    "white": "#f2f2f2",
    "red": "#c41e3a",
    "blue": "#1e3a8a",
    "dark blue": "#172554",
    "light blue": "#60a5fa",
    "green": "#15803d",
    "dark green": "#14532d",
    "army green": "#4b5320",
    "olive green": "#556b2f",
    "orange": "#f97316",
    "yellow": "#facc15",
    "purple": "#7e22ce",
    "dark purple": "#581c87",
    "pink": "#ec4899",
    "grey": "#6b7280",
    "gray": "#6b7280",
    "dark grey": "#374151",
    "silver": "#c0c0c0",
    "gold": "#d4af37",
    "brown": "#78350f",
    "beige": "#d2b48c",
    "transparent": "#d1d5db",
    "clear": "#d1d5db",
    "multicolor": None,
    "rainbow": None,
}


def _extract_material_from_options(options: Dict[str, str], title: str, tags: List[str]) -> Optional[str]:
    # First: check options for material/filament type
    for key, value in options.items():
        if key.lower() in ("material", "filament type") and value:
            v = value.upper().strip()
            if "PLA-CF" in v: return "PLA-CF"
            if "PLA+" in v: return "PLA"
            if "PLA" in v: return "PLA"
            if "PETG-CF" in v: return "PETG-CF"
            if "PETG" in v: return "PETG"
            if "ABS-GF" in v: return "ABS"
            if "ABS" in v: return "ABS"
            if "ASA" in v: return "ASA"
            if "TPU" in v: return "TPU"
            if "PA12-CF" in v: return "PA (Nylon)"
            if "PA-CF" in v: return "PA (Nylon)"
            if "PA" in v: return "PA (Nylon)"
            if "PC-ABS" in v: return "PC-ABS"
            if "PC-PBT" in v: return "PC-PBT"
            if "PC" in v: return "PC"
            if "PET-CF" in v: return "PET-CF"
    # Fallback: title/tags
    hay = f"{title} {' '.join(tags)}".upper()
    for kw, mat in _MATERIAL_KEYWORDS:
        if kw.upper() in hay:
            return mat
    return None


def _extract_kind(title: str, product_type: str, tags: List[str]) -> str:
    hay = f"{title} {product_type} {' '.join(tags)}".upper()
    for kws, kind in _KIND_MAP:
        if any(k in hay for k in kws):
            return kind
    return "Standard"


def _extract_color_from_options(options: Dict[str, str]) -> Optional[str]:
    for key, value in options.items():
        if key.lower() in ("color", "colour") and value:
            return value.strip()
    return None


def _color_to_hex(color_name: Optional[str]) -> Optional[str]:
    if not color_name:
        return None
    key = color_name.lower().strip()
    return _COLOR_HEX_MAP.get(key) or _COLOR_HEX_MAP.get(key.split()[-1])


def _parse_weight(sku: str, title: str, grams: Optional[int] = None) -> Optional[float]:
    # Check SKU ending: -1KG, -2KG, -05KG, etc.
    m = re.search(r"-(\d+\.?\d*)KG", sku.upper())
    if m:
        return float(m.group(1)) * 1000
    # Check title
    m2 = re.search(r"(\d+)\s*KG", title.upper())
    if m2:
        return float(m2.group(1)) * 1000
    if grams:
        return float(grams)
    return None


def _clean_sku(sku: str) -> Optional[str]:
    s = str(sku).strip().upper() if sku else ""
    if not s or s == "NONE":
        return None
    # Skip resin, dryer, heater, gift cards, pre-sale, RC car kits
    if any(k in s for k in (
        "RESIN", "DRYER", "HEATER", "AMS", "FILADRYER",
        "S-SL-FD", "NOTFORSALE", "GIFTCARD", "RC_CAR", "NOTFORSALEYET",
    )):
        return None
    # Skip bundle SKUs that contain '+' (multi-color packs)
    if "+" in s:
        return None
    return s


def _build_entries(product_json: Dict[str, Any]) -> List[Dict[str, Any]]:
    title = product_json.get("title", "")
    handle = product_json.get("handle", "")
    product_type = product_json.get("product_type", "")
    tags = product_json.get("tags", [])

    kind = _extract_kind(title, product_type, tags)

    option_names = [o.get("name", "").lower() for o in product_json.get("options", [])]

    seen_skus = set()
    entries: List[Dict[str, Any]] = []
    for variant in product_json.get("variants", []):
        sku = _clean_sku(variant.get("sku"))
        if not sku or sku in seen_skus:
            continue
        seen_skus.add(sku)

        option_values = [
            variant.get("option1", ""),
            variant.get("option2", ""),
            variant.get("option3", ""),
        ]
        opts = dict(zip(option_names, option_values))

        material = _extract_material_from_options(opts, title, tags) or ""
        color = _extract_color_from_options(opts)
        if not color:
            # try to parse color from variant title like "PLA / Black"
            parts = variant.get("title", "").split("/")
            if len(parts) >= 2:
                color = parts[-1].strip()

        weight_g = _parse_weight(sku, title, variant.get("grams"))

        entries.append({
            "sku": sku,
            "brand": "SUNLU",
            "product_line": material,
            "material": material,
            "filament_kind": kind,
            "color_name": color,
            "color_hex": _color_to_hex(color),
            "diameter_mm": 1.75,
            "weight_g": weight_g,
            "initial_net_weight_g": weight_g,
            "empty_spool_weight_g": None,
            "nozzle_temp_c": None,
            "bed_temp_c": None,
            "print_speed_mm_s": None,
            "source_url": f"{SHOP_BASE}/products/{handle}",
            "tags": tags,
        })
    return entries


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def crawl() -> List[Dict[str, Any]]:
    url = f"{SHOP_BASE}/products.json?limit=250"
    print(f"Fetching {url}")
    resp = _get(url)
    products = resp.json().get("products", [])
    print(f"Loaded {len(products)} products.")

    entries: List[Dict[str, Any]] = []
    skipped = 0
    for i, product in enumerate(products, 1):
        new_entries = _build_entries(product)
        if new_entries:
            entries.extend(new_entries)
            print(f"[{i}/{len(products)}] {product.get('handle','')}: {len(new_entries)} SKU(s)")
        else:
            skipped += 1

    catalog = {
        "brand": "SUNLU",
        "source": SHOP_BASE,
        "crawled_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "entry_count": 0,
        "entries": [],
    }

    # global dedupe: keep first SKU, prefer entries with material/color over empty ones
    by_sku: Dict[str, Dict[str, Any]] = {}
    for e in entries:
        sku = e["sku"]
        existing = by_sku.get(sku)
        if existing is None:
            by_sku[sku] = e
        elif not existing.get("material") and e.get("material"):
            by_sku[sku] = e
        elif not existing.get("color_name") and e.get("color_name"):
            by_sku[sku] = e

    # drop entries with empty material
    final = [e for e in by_sku.values() if e.get("material")]
    catalog["entries"] = final
    catalog["entry_count"] = len(final)

    CATALOG_PATH.write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    print(f"\nSaved {len(final)} entries to {CATALOG_PATH}")
    if skipped:
        print(f"{skipped} products skipped (non-filament / no SKU).")
    return final


if __name__ == "__main__":
    crawl()
