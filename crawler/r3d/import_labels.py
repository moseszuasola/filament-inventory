"""Import R3D filament labels from a Google Drive folder into the catalog.

Each label is OCR'd with macOS Vision (Chinese + English + barcodes). The SKU is
read from the label's QR code (R3D stock labels encode `R3D...` in a QR). The
material, color, filament kind and print temps are translated from the printed
Chinese text. Entries are merged into `crawler/r3d/catalog.json` and tagged
`MANUAL` so a re-crawl preserves them.

Usage:
    python3 -m crawler.r3d.import_labels <gdrive_folder_url> [--dry-run]
    python3 -m crawler.r3d.import_labels <local_image_dir> [--dry-run]

Examples:
    python3 -m crawler.r3d.import_labels "https://drive.google.com/drive/folders/ABC123"
    python3 -m crawler.r3d.import_labels ./label_images
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
CATALOG_PATH = ROOT / "catalog.json"
OCR_SWIFT = ROOT.parent / "ocr.swift"
OCR_BIN = ROOT.parent / "ocr"
CACHE_PATH = ROOT / "ocr_cache.json"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".gif", ".bmp"}

# --------------------------------------------------------------------------- #
# Chinese -> English translation maps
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
    ("尼龙", "PA (Nylon)"),
    ("ABS", "ABS"),
    ("ASA", "ASA"),
    ("TPU", "TPU"),
    ("PC", "PC"),
    ("PVA", "PVA"),
    ("PPS", "PPS"),
]

_COLOR_MAP = [
    # (Chinese, English, hex) - longer phrases first, checked in order
    ("中国红", "Chinese Red", "#c8102e"),
    ("酒红色", "Wine Red", "#722f37"),
    ("酒红", "Wine Red", "#722f37"),
    ("荧光绿", "Glow Green", "#7cfc00"),
    ("荧光橙", "Glow Orange", "#ff8c00"),
    ("荧光黄", "Glow Yellow", "#f4ff00"),
    ("荧光蓝", "Glow Blue", "#00bfff"),
    ("荧光粉", "Glow Pink", "#ff1493"),
    ("薄荷色", "Mint", "#98ff98"),
    ("肤色", "Skin", "#f5cba7"),
    ("藏青", "Navy", "#1b2a4a"),
    ("宝蓝色", "Royal Blue", "#4169e1"),
    ("宝蓝", "Royal Blue", "#4169e1"),
    ("天蓝色", "Sky Blue", "#38bdf8"),
    ("天蓝", "Sky Blue", "#38bdf8"),
    ("湖蓝色", "Lake Blue", "#0076a3"),
    ("湖蓝", "Lake Blue", "#0076a3"),
    ("浅蓝色", "Light Blue", "#60a5fa"),
    ("浅蓝", "Light Blue", "#60a5fa"),
    ("深蓝色", "Dark Blue", "#172554"),
    ("深蓝", "Dark Blue", "#172554"),
    ("蓝紫色", "Blue Violet", "#5d4a9e"),
    ("蓝紫", "Blue Violet", "#5d4a9e"),
    ("紫罗兰", "Violet", "#8b5cf6"),
    ("紫色", "Purple", "#7e22ce"),
    ("深紫色", "Dark Purple", "#581c87"),
    ("深紫", "Dark Purple", "#581c87"),
    ("军绿色", "Army Green", "#4b5320"),
    ("军绿", "Army Green", "#4b5320"),
    ("橄榄绿", "Olive Green", "#556b2f"),
    ("深绿色", "Dark Green", "#14532d"),
    ("深绿", "Dark Green", "#14532d"),
    ("翠绿色", "Emerald Green", "#2e8b57"),
    ("翠绿", "Emerald Green", "#2e8b57"),
    ("墨绿色", "Dark Green", "#14532d"),
    ("墨绿", "Dark Green", "#14532d"),
    ("黄色", "Yellow", "#facc15"),
    ("橙色", "Orange", "#f97316"),
    ("橘红色", "Orange Red", "#ff4500"),
    ("橘红", "Orange Red", "#ff4500"),
    ("红色", "Red", "#c41e3a"),
    ("浅粉色", "Light Pink", "#ffb6c1"),
    ("浅粉", "Light Pink", "#ffb6c1"),
    ("粉色", "Pink", "#ec4899"),
    ("深灰色", "Dark Grey", "#374151"),
    ("深灰", "Dark Grey", "#374151"),
    ("浅灰色", "Light Grey", "#d1d5db"),
    ("浅灰", "Light Grey", "#d1d5db"),
    ("灰色", "Grey", "#6b7280"),
    ("银色", "Silver", "#c0c0c0"),
    ("金色", "Gold", "#d4af37"),
    ("棕色", "Brown", "#78350f"),
    ("卡其色", "Khaki", "#c3b091"),
    ("卡其", "Khaki", "#c3b091"),
    ("米白色", "Off White", "#f5f5f0"),
    ("米白", "Off White", "#f5f5f0"),
    ("米色", "Beige", "#d2b48c"),
    ("乳白色", "Off White", "#f5f5f0"),
    ("乳白", "Off White", "#f5f5f0"),
    ("冷白色", "Cold White", "#e8e8e8"),
    ("冷白", "Cold White", "#e8e8e8"),
    ("雪花白", "Snow White", "#f8f8f8"),
    ("雪白", "Snow White", "#f8f8f8"),
    ("透明蓝", "Transparent Blue", "#9ec5e8"),
    ("透明紫", "Transparent Purple", "#cbb3e0"),
    ("透明", "Transparent", "#d1d5db"),
    ("黑色", "Black", "#1a1a1a"),
    ("白色", "White", "#f2f2f2"),
    ("蓝色", "Blue", "#1e3a8a"),
    ("绿色", "Green", "#15803d"),
    ("青色", "Cyan", "#22d3ee"),
    ("肉色", "Flesh", "#f5cba7"),
    ("木头", "Wood", "#8b5a2b"),
    ("木色", "Wood", "#8b5a2b"),
    ("大理石", "Marble", "#e5e0d8"),
    ("彩虹", "Rainbow", None),
    ("夜光", "Glow in the Dark", None),
    ("荧光", "Glow in the Dark", None),
]

_KIND_MAP = [
    (("哑光", "matte"), "Matte"),
    (("丝绸", "丝光", "silk"), "Silk"),
    (("夜光", "荧光", "glow"), "Glow in the Dark"),
    (("碳纤维", "carbon"), "Carbon Fiber"),
    (("大理石", "marble"), "Marble"),
    (("木质", "木头", "wood"), "Wood"),
    (("透明", "translucent", "clear"), "Transparent/Clear"),
    (("双色", "dual"), "Dual-Color"),
    (("变色", "temperature"), "Temperature-Change"),
    (("彩虹", "rainbow"), "Rainbow/Multicolor"),
    (("闪光", "glitter"), "Glitter"),
    (("金属", "metallic"), "Metallic"),
    (("砂岩", "sandstone"), "Sandstone"),
    (("磨砂", "frosted"), "Frosted"),
]

SKU_RE = re.compile(r"R3D[A-Za-z0-9-]{4,}")


# --------------------------------------------------------------------------- #
# OCR
# --------------------------------------------------------------------------- #
def _ensure_ocr_binary() -> Path:
    if not OCR_BIN.exists():
        print(f"Compiling OCR tool ({OCR_SWIFT.name})...")
        subprocess.run(
            ["swiftc", "-O", str(OCR_SWIFT), "-o", str(OCR_BIN)],
            check=True, capture_output=True,
        )
    return OCR_BIN


def _load_cache() -> Dict[str, Any]:
    if CACHE_PATH.exists():
        try:
            return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def _save_cache(cache: Dict[str, Any]) -> None:
    CACHE_PATH.write_text(json.dumps(cache, indent=2), encoding="utf-8")


def ocr_image(bin_path: Path, image: Path, cache: Dict[str, Any]) -> Dict[str, Any]:
    if str(image) in cache:
        return cache[str(image)]
    proc = subprocess.run([str(bin_path), str(image)], capture_output=True, text=True, timeout=120)
    result: Dict[str, Any] = {}
    if proc.returncode == 0:
        try:
            result = json.loads(proc.stdout)
        except Exception:  # noqa: BLE001
            result = {}
    cache[str(image)] = result
    return result


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
def _extract_material(text: List[str]) -> Optional[str]:
    hay = " ".join(text).upper()
    for kw, mat in _MATERIAL_KEYWORDS:
        if kw.upper() in hay:
            return mat
    return None


def _extract_color(text: List[str]) -> Tuple[Optional[str], Optional[str]]:
    for line in text:
        for zh, en, hexv in _COLOR_MAP:
            if zh in line:
                return en, hexv
    return None, None


def _extract_kind(text: List[str]) -> str:
    hay = " ".join(text)
    for kws, kind in _KIND_MAP:
        if any(k.lower() in hay.lower() for k in kws):
            return kind
    return "Standard"


def _extract_temps(text: List[str]) -> Tuple[Optional[float], Optional[float]]:
    nozzle = bed = None
    joined = " ".join(t for t in text if t)
    nozzle_block = re.search(r"喷嘴.{0,40}?(\d+)-(\d+)°", joined)
    if nozzle_block:
        nozzle = float(nozzle_block.group(1))
    bed_block = re.search(r"热床.{0,40}?(\d+)-(\d+)°", joined)
    if bed_block:
        bed = float(bed_block.group(1))
    return nozzle, bed


def _extract_sku(result: Dict[str, Any], text: List[str]) -> Optional[str]:
    for bc in result.get("barcodes", []):
        value = bc.get("value", "").strip()
        if SKU_RE.match(value.upper()):
            return value.upper()
    for line in text:
        m = SKU_RE.search(line)
        if m:
            return m.group(0).upper()
    return None


def _sku_from_filename(path: Path) -> Optional[str]:
    stem = path.stem.upper().strip()
    if SKU_RE.match(stem):
        return stem
    return None


def parse_label(result: Dict[str, Any], image: Path) -> Dict[str, Any]:
    text = [t.get("text", "") for t in result.get("text", [])]
    sku = _extract_sku(result, text) or _sku_from_filename(image)
    material = _extract_material(text)
    color, hexv = _extract_color(text)
    kind = _extract_kind(text)
    nozzle, bed = _extract_temps(text)
    return {
        "sku": sku,
        "material": material,
        "color_name": color,
        "color_hex": hexv,
        "filament_kind": kind,
        "nozzle_temp_c": nozzle,
        "bed_temp_c": bed,
        "source_text": " | ".join(text),
    }


def build_entry(parsed: Dict[str, Any]) -> Dict[str, Any]:
    material = parsed.get("material") or "PETG"
    return {
        "sku": parsed["sku"],
        "brand": "R3D",
        "product_line": material,
        "material": material,
        "filament_kind": parsed.get("filament_kind") or "Standard",
        "color_name": parsed.get("color_name"),
        "color_hex": parsed.get("color_hex"),
        "diameter_mm": 1.75,
        "weight_g": 1000.0,
        "initial_net_weight_g": 1000.0,
        "empty_spool_weight_g": None,
        "nozzle_temp_c": parsed.get("nozzle_temp_c"),
        "bed_temp_c": parsed.get("bed_temp_c"),
        "print_speed_mm_s": None,
        "source_url": "",
        "tags": ["MANUAL"],
    }


# --------------------------------------------------------------------------- #
# Catalog merge
# --------------------------------------------------------------------------- #
def merge_entries(new_entries: List[Dict[str, Any]], dry_run: bool = False) -> Tuple[int, int]:
    existing: List[Dict[str, Any]] = []
    if CATALOG_PATH.exists():
        try:
            existing = json.loads(CATALOG_PATH.read_text(encoding="utf-8")).get("entries", [])
        except Exception:  # noqa: BLE001
            existing = []

    by_sku = {e.get("sku"): e for e in existing if e.get("sku")}
    added = 0
    updated = 0
    for entry in new_entries:
        sku = entry["sku"]
        if sku in by_sku:
            by_sku[sku] = entry
            updated += 1
        else:
            by_sku[sku] = entry
            added += 1

    entries = sorted(by_sku.values(), key=lambda e: e["sku"])
    if not dry_run:
        catalog = {
            "brand": "R3D",
            "source": "https://r3dprint.com",
            "crawled_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "entry_count": len(entries),
            "entries": entries,
        }
        CATALOG_PATH.write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    return added, updated


# --------------------------------------------------------------------------- #
# Image collection
# --------------------------------------------------------------------------- #
def _download_folder(url: str) -> Path:
    try:
        import gdown  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise SystemExit("Install gdown first: pip3 install gdown") from exc
    out = Path(tempfile.mkdtemp(prefix="r3d_labels_"))
    print(f"Downloading folder to {out} ...")
    gdown.download_folder(url, output=str(out), quiet=False, use_md5=True)
    return out


def collect_images(source: str) -> List[Path]:
    src = Path(source)
    if src.is_dir():
        images = sorted(p for p in src.rglob("*") if p.suffix.lower() in IMAGE_EXTS)
        if not images:
            raise SystemExit(f"No images found in {src}")
        return images
    if "drive.google.com" in source or "drive.usercontent.google.com" in source:
        folder = _download_folder(source)
        images = sorted(p for p in folder.rglob("*") if p.suffix.lower() in IMAGE_EXTS)
        if not images:
            raise SystemExit("No images found in the Drive folder")
        return images
    raise SystemExit("Expected a Google Drive folder URL or a local image directory.")


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    source = sys.argv[1]
    dry_run = "--dry-run" in sys.argv

    images = collect_images(source)
    print(f"Found {len(images)} image(s).")

    bin_path = _ensure_ocr_binary()
    cache = _load_cache()

    parsed_rows: List[Tuple[Path, Dict[str, Any]]] = []
    for i, img in enumerate(images, 1):
        result = ocr_image(bin_path, img, cache)
        parsed = parse_label(result, img)
        sku = parsed.get("sku")
        status = sku or "NO-SKU"
        print(f"[{i}/{len(images)}] {img.name}: {status} | "
              f"{parsed.get('material') or '?'} | {parsed.get('color_name') or '?'}")
        parsed_rows.append((img, parsed))

    new_entries: List[Dict[str, Any]] = []
    needs_review: List[Tuple[Path, Dict[str, Any]]] = []
    for img, parsed in parsed_rows:
        if parsed.get("sku") and parsed.get("color_name"):
            new_entries.append(build_entry(parsed))
        else:
            needs_review.append((img, parsed))

    _save_cache(cache)

    if new_entries:
        added, updated = merge_entries(new_entries, dry_run=dry_run)
        action = "Would add/update" if dry_run else "Added/updated"
        total = "n/a"
        if not dry_run and CATALOG_PATH.exists():
            total = CATALOG_PATH.read_text(encoding="utf-8").count('"sku"')
        print(f"\n{action} {added} new + {updated} updated entries in {CATALOG_PATH.name} (total now {total}).")
    else:
        print("\nNo complete entries to import.")

    if needs_review:
        print(f"\n{len(needs_review)} label(s) need manual review (missing SKU or color):")
        for img, parsed in needs_review:
            print(f"  - {img.name}: {parsed.get('source_text')[:120]}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
