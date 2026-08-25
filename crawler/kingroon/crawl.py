"""Kingroon 3D catalog crawler.

Generates `crawler/kingroon/catalog.json` by querying the Shopify products.json
endpoint. Deduplicates variants by SKU (same SKU across regions).

Usage:
    python3 -m crawler.kingroon.crawl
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

SHOP_BASE = "https://www.kingroon.com"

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
    ("PET-CF", "PET-CF"),
    ("PETG-CF", "PETG-CF"),
    ("PET-GF", "PET-GF"),
    ("PETG", "PETG"),
    ("PLA-CF", "PLA-CF"),
    ("LW-PLA", "LW-PLA"),
    ("HT-PLA", "HT-PLA"),
    ("PLA", "PLA"),
    ("PC-ABS", "PC-ABS"),
    ("PC-PBT", "PC-PBT"),
    ("PA612", "PA (Nylon)"),
    ("PA12", "PA (Nylon)"),
    ("NYLON", "PA (Nylon)"),
    ("ABS", "ABS"),
    ("ASA", "ASA"),
    ("TPU", "TPU"),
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
    (("DUAL-COLOR", "DUAL COLOR", "DUAL"), "Dual-Color"),
    (("TRI-COLOR", "TRI COLOR", "TRICOLOR", "RAINBOW"), "Rainbow/Multicolor"),
    (("TEMPERATURE", "TEMP-CHANGE", "UV-CHANGE"), "Temperature-Change"),
    (("SANDSTONE",), "Sandstone"),
    (("FROSTED",), "Frosted"),
    (("METALLIC",), "Metallic"),
    (("REFILL",), "Standard"),
    (("HS", "HIGH SPEED"), "High Speed"),
]

_COLOR_HEX_MAP = {
    "black": "#1a1a1a",
    "white": "#f2f2f2",
    "cold white": "#e8e8e8",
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
    "other": None,
}


def _extract_material(title: str, product_type: str, tags: List[str]) -> Optional[str]:
    hay = f"{title} {product_type} {' '.join(tags)}".upper()
    for kw, mat in _MATERIAL_KEYWORDS:
        if kw in hay:
            return mat
    return None


def _extract_kind(title: str, product_type: str, tags: List[str]) -> str:
    hay = f"{title} {product_type} {' '.join(tags)}".upper()
    for kws, kind in _KIND_MAP:
        if any(k in hay for k in kws):
            return kind
    return "Standard"


def _color_to_hex(color_name: Optional[str]) -> Optional[str]:
    if not color_name:
        return None
    key = color_name.lower().strip()
    return _COLOR_HEX_MAP.get(key) or _COLOR_HEX_MAP.get(key.split()[-1])


def _parse_weight(value: str, grams: Optional[int] = None) -> Optional[float]:
    if value:
        m = re.search(r"(\d+(?:\.\d+)?)\s*KG", value.upper())
        if m:
            return float(m.group(1)) * 1000
    if grams:
        return float(grams)
    return None


def _clean_sku(sku: Optional[str]) -> Optional[str]:
    if not sku:
        return None
    s = str(sku).strip().upper()
    if not s or s == "NONE" or "*" in s:
        return None
    # skip bundle SKUs like "SKU*3", "RANDOM*100", "SILK*10"
    if re.search(r"^(SKU|RANDOM|SILK)\*", s):
        return None
    return s


def _build_entries(product_json: Dict[str, Any]) -> List[Dict[str, Any]]:
    title = product_json.get("title", "")
    handle = product_json.get("handle", "")
    product_type = product_json.get("product_type", "")
    tags = product_json.get("tags", [])

    material = _extract_material(title, product_type, tags)
    if not material:
        return []  # skip non-filament products

    kind = _extract_kind(title, product_type, tags)
    product_line = material  # Kingroon titles are descriptive; use material as product line

    options = product_json.get("options", [])
    option_names = [o.get("name", "").lower() for o in options]

    seen_skus = set()
    entries: List[Dict[str, Any]] = []
    for variant in product_json.get("variants", []):
        sku = _clean_sku(variant.get("sku", ""))
        if not sku or sku in seen_skus:
            continue
        seen_skus.add(sku)

        option_values = [
            variant.get("option1", ""),
            variant.get("option2", ""),
            variant.get("option3", ""),
        ]
        opts = dict(zip(option_names, option_values))

        # color usually in option3 (the last option) for Kingroon
        color = opts.get("color", "")
        if not color:
            for key, value in opts.items():
                if "color" in key:
                    color = value
                    break
        if color and color.lower() in ("default title", "title"):
            color = ""

        weight = opts.get("weight", opts.get("net weight", ""))
        weight_g = _parse_weight(weight, variant.get("grams"))

        entries.append({
            "sku": sku,
            "brand": "Kingroon",
            "product_line": product_line,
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
    for i, product in enumerate(products, 1):
        new_entries = _build_entries(product)
        if new_entries:
            entries.extend(new_entries)
            print(f"[{i}/{len(products)}] {product.get('handle','')}: {len(new_entries)} SKU(s)")
        else:
            print(f"[{i}/{len(products)}] {product.get('handle','')}: skipped (non-filament)")

    catalog = {
        "brand": "Kingroon",
        "source": SHOP_BASE,
        "crawled_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "entry_count": len(entries),
        "entries": entries,
    }
    CATALOG_PATH.write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    print(f"\nSaved {len(entries)} entries to {CATALOG_PATH}")
    return entries


if __name__ == "__main__":
    crawl()
