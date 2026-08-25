"""Polymaker catalog crawler.

Generates `crawler/polymaker/catalog.json` by querying the Shopify `.js` endpoint
for every product URL discovered in the sitemap. The `.js` endpoint returns
structured product + variant data including SKU, color, diameter, and weight.

Usage:
    python3 -m crawler.polymaker.crawl

The crawler is polite: ~0.7s between requests and caches the URL lists locally.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).parent
CATALOG_PATH = ROOT / "catalog.json"
SKU_URLS_PATH = ROOT / "sku_urls.txt"
PRODUCT_URLS_PATH = ROOT / "product_urls.txt"

SHOP_BASE = "https://shop.polymaker.com"
SITE_BASE = "https://polymaker.com"

# --------------------------------------------------------------------------- #
# HTTP helpers
# --------------------------------------------------------------------------- #
def _get(url: str) -> requests.Response:
    resp = requests.get(
        url,
        timeout=30,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; FilamentInventoryBot/1.0)"
        },
    )
    resp.raise_for_status()
    return resp


def _handle_from_url(url: str) -> Optional[str]:
    path = urlparse(url).path
    if path.startswith("/products/"):
        return path.split("/")[2]
    if path.startswith("/product/"):
        return path.split("/")[2]
    return None


# --------------------------------------------------------------------------- #
# Field inference
# --------------------------------------------------------------------------- #
def _extract_product_line(title: str) -> str:
    """Pull the leading product family out of a Shopify product title."""
    if not title:
        return ""
    clean = title.replace("™", "").strip()
    # e.g. 'PolyLite PLA Pro' -> 'PolyLite'
    m = re.match(r"^(Poly[a-zA-Z]+)\s", clean)
    if m:
        return m.group(1)
    # e.g. 'Panchroma Matte PLA' -> 'Panchroma'
    m = re.match(r"^(Panchroma)\s", clean)
    if m:
        return "Panchroma"
    m = re.match(r"^(Fiberon)\s", clean)
    if m:
        return "Fiberon"
    return clean.split()[0]

def _extract_material(title: str) -> Optional[str]:
    if not title:
        return None
    title_up = title.upper()
    keywords = [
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
        ("PVA", "PVA"),
        ("PPS", "PPS"),
        ("CoPE", "CoPE"),
    ]
    for kw, mat in keywords:
        if kw in title_up:
            return mat
    return None


def _extract_kind(title: str, product_type: str) -> str:
    title_up = (title or "").upper()
    kind_map = [
        (("MATTE", "MATTE PLA"), "Matte"),
        (("SILK", "SILK PLA"), "Silk"),
        (("GLOW", "GLOW IN THE DARK"), "Glow in the Dark"),
        (("WOOD", "WOOD PLA"), "Wood"),
        (("CARBON FIBER", "CF"), "Carbon Fiber"),
        (("MARBLE", "MARBLE PLA"), "Marble"),
        (("GLITTER", "GLITTER PLA"), "Glitter"),
        (("TRANSLUCENT", "CLEAR"), "Transparent/Clear"),
        (("DUAL", "DUAL-COLOR"), "Dual-Color"),
        (("TEMPERATURE", "TEMP-CHANGE"), "Temperature-Change"),
        (("SANDSTONE",), "Sandstone"),
        (("FROSTED",), "Frosted"),
        (("METALLIC",), "Metallic"),
        (("RAINBOW", "MULTICOLOR"), "Rainbow/Multicolor"),
        (("LW-PLA", "FOAM"), "LW-PLA / Foam"),
    ]
    for kws, kind in kind_map:
        if any(k in title_up for k in kws):
            return kind
    return "Standard"


def _parse_weight(option: str) -> Optional[float]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*kg", option, re.I)
    if m:
        return float(m.group(1)) * 1000
    return None


def _parse_diameter(option: str) -> Optional[float]:
    m = re.search(r"(\d+\.?\d*)\s*mm", option)
    if m:
        return float(m.group(1))
    return None


def _color_to_hex(color_name: Optional[str]) -> Optional[str]:
    """Best-effort mapping of common color names to approximate hex."""
    if not color_name:
        return None
    cmap = {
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
        "army beige": "#a89f91",
        "transparent": "#d1d5db",
        "clear": "#d1d5db",
    }
    return cmap.get(color_name.lower().strip())


# --------------------------------------------------------------------------- #
# Build entries from Shopify product JSON
# --------------------------------------------------------------------------- #
def _build_entries(product_json: Dict[str, Any]) -> List[Dict[str, Any]]:
    title = product_json.get("title", "")
    handle = product_json.get("handle", "")
    product_type = product_json.get("type", "")
    tags = product_json.get("tags", [])
    material = _extract_material(title) or _extract_material(product_type) or ""
    product_line = _extract_product_line(title)
    filament_kind = _extract_kind(title, product_type)

    options = product_json.get("options", [])
    option_names = [o.get("name", "").lower() for o in options]

    entries: List[Dict[str, Any]] = []
    for variant in product_json.get("variants", []):
        sku = variant.get("sku", "").strip()
        if not sku:
            continue
        option_values = [
            variant.get("option1", ""),
            variant.get("option2", ""),
            variant.get("option3", ""),
        ]
        # Map option names to values (shopify option names are localized to English).
        opts = dict(zip(option_names, option_values))
        color = opts.get("color", "")
        diameter = opts.get("diameter", "")
        weight = opts.get("weight", "")
        if not color:
            # Fallback: use the variant title or the last option value.
            color = option_values[-1] if option_values else ""
        if color and color.lower() in ("default title", "title"):
            color = ""

        weight_g = _parse_weight(weight) if weight else variant.get("weight")
        if weight_g is None and variant.get("weight"):
            weight_g = float(variant["weight"])
        diameter_mm = _parse_diameter(diameter)


        entries.append({
            "sku": sku,
            "brand": "Polymaker",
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
# Main
# --------------------------------------------------------------------------- #
def crawl() -> List[Dict[str, Any]]:
    urls = _load_product_urls()
    print(f"Loaded {len(urls)} product URLs.")
    if not urls:
        print("Run the URL discovery step first (see discover.py).")
        return []

    entries: List[Dict[str, Any]] = []
    failed: List[str] = []
    for i, url in enumerate(urls, 1):
        handle = _handle_from_url(url)
        if not handle:
            continue
        js_url = f"{SHOP_BASE}/products/{handle}.js"
        try:
            product_json = _get(js_url).json()
            new_entries = _build_entries(product_json)
            entries.extend(new_entries)
            print(f"[{i}/{len(urls)}] {handle}: {len(new_entries)} SKU(s)")
        except Exception as exc:
            failed.append(url)
            print(f"[{i}/{len(urls)}] {handle}: failed ({exc})")
        time.sleep(0.7)

    catalog = {
        "brand": "Polymaker",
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
