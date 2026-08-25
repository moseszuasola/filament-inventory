"""R3D Print catalog crawler.

Generates `crawler/r3d/catalog.json` by querying the Shopify products.json
endpoint. R3D's store exposes the full catalog in a single page, so this
 crawler uses products.json directly rather than per-product .js files.

Usage:
    python3 -m crawler.r3d.crawl

The crawler is polite: 0.5 s between any re-tried requests and writes the
discovered URL list if it does not exist yet.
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
PRODUCT_URLS_PATH = ROOT / "product_urls.txt"

SHOP_BASE = "https://r3dprint.com"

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
    ("LW-PLA", "LW-PLA"),
    ("HT-PLA", "HT-PLA"),
    ("PLA PRO", "PLA"),
    ("PLA", "PLA"),
    ("PETG", "PETG"),
    ("PET-CF", "PET-CF"),
    ("PET-GF", "PET-GF"),
    ("ABS", "ABS"),
    ("ASA", "ASA"),
    ("PC-ABS", "PC-ABS"),
    ("PC-PBT", "PC-PBT"),
    ("PC", "PC"),
    ("PA612", "PA (Nylon)"),
    ("PA12", "PA (Nylon)"),
    ("PA6", "PA (Nylon)"),
    ("CoPA", "PA (Nylon)"),
    ("NYLON", "PA (Nylon)"),
    ("TPU", "TPU"),
    ("PEBA", "TPU"),
    ("PVA", "PVA"),
    ("PPS", "PPS"),
    ("CoPE", "CoPE"),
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


def _extract_product_line(title: str) -> str:
    """Use the product title (minus 'Filament') as the product line for R3D."""
    clean = title.replace("™", "").strip()
    clean = re.sub(r"\s*\|\s*.*$", "", clean)  # drop trailing promo text
    clean = re.sub(r"\s+Filament\s*$", "", clean, flags=re.I)
    return clean.strip()


def _parse_weight(value: str, grams: Optional[int] = None) -> Optional[float]:
    if value:
        m = re.search(r"(\d+(?:\.\d+)?)\s*KG", value.upper())
        if m:
            return float(m.group(1)) * 1000
    if grams:
        return float(grams)
    return None


def _parse_diameter(value: str) -> Optional[float]:
    if not value:
        return None
    m = re.search(r"(\d+\.?\d*)\s*MM", value.upper())
    if m:
        return float(m.group(1))
    return None


def _color_to_hex(color_name: Optional[str]) -> Optional[str]:
    if not color_name:
        return None
    key = color_name.lower().strip()
    # Try exact match first, then last token (handles "Matte White" -> "white").
    return _COLOR_HEX_MAP.get(key) or _COLOR_HEX_MAP.get(key.split()[-1])


# --------------------------------------------------------------------------- #
# Build entries from Shopify product JSON
# --------------------------------------------------------------------------- #
def _build_entries(product_json: Dict[str, Any]) -> List[Dict[str, Any]]:
    title = product_json.get("title", "")
    handle = product_json.get("handle", "")
    product_type = product_json.get("product_type", "")
    tags = product_json.get("tags", [])

    material = _extract_material(title, product_type, tags) or ""
    product_line = _extract_product_line(title)
    filament_kind = _extract_kind(title, product_type, tags)

    options = product_json.get("options", [])
    option_names = [o.get("name", "").lower() for o in options]

    entries: List[Dict[str, Any]] = []
    for variant in product_json.get("variants", []):
        sku = (variant.get("sku") or "").strip()
        if not sku:
            continue

        option_values = [
            variant.get("option1", ""),
            variant.get("option2", ""),
            variant.get("option3", ""),
        ]
        opts = dict(zip(option_names, option_values))

        # Color may live under a localized name.
        color = opts.get("color", "")
        if not color:
            for key, value in opts.items():
                if "color" in key or key in ("uv-change", "颜色"):
                    color = value
                    break
        if color and color.lower() in ("default title", "title"):
            color = ""

        weight = opts.get("net weight", opts.get("net-weight", ""))
        diameter = ""
        for key, value in opts.items():
            if "diameter" in key or key in ("dameter", "diamter"):
                diameter = value
                break

        weight_g = _parse_weight(weight, variant.get("grams"))
        diameter_mm = _parse_diameter(diameter)

        entries.append({
            "sku": sku,
            "brand": "R3D",
            "product_line": product_line,
            "material": material,
            "filament_kind": filament_kind,
            "color_name": color,
            "color_hex": _color_to_hex(color),
            "diameter_mm": diameter_mm,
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
# Product discovery
# --------------------------------------------------------------------------- #
def _load_product_urls() -> List[str]:
    if PRODUCT_URLS_PATH.exists():
        return [ln.strip() for ln in PRODUCT_URLS_PATH.read_text().splitlines() if ln.strip()]
    return []


# --------------------------------------------------------------------------- #
# Manual / label-derived entry preservation
# --------------------------------------------------------------------------- #
MANUAL_TAG = "MANUAL"


def _load_existing_entries() -> Dict[str, Dict[str, Any]]:
    """Load the current catalog keyed by SKU, if it exists."""
    if not CATALOG_PATH.exists():
        return {}
    try:
        data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    return {e.get("sku"): e for e in data.get("entries", []) if e.get("sku")}


def _preserve_manual_entries(existing: Dict[str, Dict[str, Any]], fresh_skus: set) -> List[Dict[str, Any]]:
    """Keep manual/label-derived entries that are not present in the fresh crawl."""
    preserved = [
        e for sku, e in existing.items()
        if sku not in fresh_skus and MANUAL_TAG in e.get("tags", [])
    ]
    return preserved


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def crawl() -> List[Dict[str, Any]]:
    urls = _load_product_urls()
    print(f"Loaded {len(urls)} product URLs.")
    if not urls:
        print("Run the URL discovery step first (see discover.py).")
        return []

    existing = _load_existing_entries()
    entries: List[Dict[str, Any]] = []
    failed: List[str] = []

    for i, url in enumerate(urls, 1):
        handle = url.split("/products/")[-1].split("?")[0]
        js_url = f"{SHOP_BASE}/products/{handle}.js"
        try:
            product_json = _get(js_url).json()
            new_entries = _build_entries(product_json)
            entries.extend(new_entries)
            print(f"[{i}/{len(urls)}] {handle}: {len(new_entries)} SKU(s)")
        except Exception as exc:
            failed.append(url)
            print(f"[{i}/{len(urls)}] {handle}: failed ({exc})")
        time.sleep(0.5)

    fresh_skus = {e["sku"] for e in entries}
    preserved = _preserve_manual_entries(existing, fresh_skus)
    if preserved:
        entries = preserved + entries
        print(f"Preserved {len(preserved)} manual/label entries not on the live store.")

    catalog = {
        "brand": "R3D",
        "source": SHOP_BASE,
        "crawled_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "entry_count": len(entries),
        "entries": entries,
    }
    CATALOG_PATH.write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    print(f"\nSaved {len(entries)} entries to {CATALOG_PATH}")
    if failed:
        print(f"{len(failed)} products failed to parse.")
    return entries


if __name__ == "__main__":
    crawl()
