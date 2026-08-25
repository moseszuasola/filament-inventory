"""Flask API Gateway — the only entry point for the frontend.

Initialises each subsystem independently inside a try/except so a failure
in one module (e.g. no BLE adapter, Ollama down) never takes the whole app
down. Failed subsystems return graceful HTTP 503s on their endpoints while
the rest of the app keeps working.
"""

from __future__ import annotations

import logging
import os
import random
import re
import shutil
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse, parse_qs

import requests
from flask import Flask, jsonify, request, send_from_directory, send_file

import config
import runtime_settings as rs
from database.sqlite_repository import SQLiteRepository
from core.inventory_manager import InventoryManager
from core.ai_parser import AIParser


def _generate_invoice_number() -> str:
    """Generate INV-YYYYMMDD-XXXX invoice number."""
    today = datetime.now().strftime("%Y%m%d")
    rand = random.randint(1000, 9999)
    return f"INV-{today}-{rand}"

logging.basicConfig(
    level=logging.DEBUG if config.DEBUG else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("filament")

# Dedicated executor for asyncio BLE scan — avoids event-loop conflicts in WSGI workers.
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="asyncio_worker")

# --------------------------------------------------------------------------- #
# Flask app + static folder wiring
# --------------------------------------------------------------------------- #
app = Flask(__name__, static_folder="static", static_url_path="/static")

# --------------------------------------------------------------------------- #
# Subsystem init — each isolated so one failure doesn't kill the rest
# --------------------------------------------------------------------------- #
db: Optional[SQLiteRepository] = None
inventory: Optional[InventoryManager] = None
ai_parser: Optional[AIParser] = None
printer: Any = None  # BasePrinter

try:
    db = SQLiteRepository()
    db.connect()
    db.initialise()
    inventory = InventoryManager(db)
    logger.info("Database + inventory manager ready.")
except Exception as exc:  # noqa: BLE001
    logger.exception("Database init failed: %s", exc)


def _init_ai() -> None:
    """(Re)initialise the AI subsystem from current runtime settings."""
    global ai_parser
    try:
        from ai.factory import get_provider
        from core.ai_parser import AIParser as _AIParser
        provider = get_provider()
        if provider is None:
            logger.info("AI provider not configured; AI parse endpoint unavailable.")
            ai_parser = None
            return
        ai_parser = _AIParser(provider)
        logger.info("AI parser ready (provider=%s).",
                     ai_parser._provider.__class__.__name__)
    except Exception as exc:  # noqa: BLE001
        logger.exception("AI init failed (non-fatal): %s", exc)
        ai_parser = None


_init_ai()


def _init_printer() -> None:
    """(Re)initialise the printer subsystem from current runtime settings."""
    global printer
    try:
        from hardware.factory import get_printer
        printer = get_printer()
        logger.info("Printer ready: %s", printer.__class__.__name__)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Printer init failed (non-fatal): %s", exc)
        printer = None


_init_printer()


def _require_inventory() -> InventoryManager:
    if inventory is None:
        raise RuntimeError("Inventory subsystem unavailable.")
    return inventory


# --------------------------------------------------------------------------- #
# Health
# --------------------------------------------------------------------------- #
@app.route("/api/health")
def health():
    return jsonify({
        "status": "ok",
        "database": db is not None,
        "ai": ai_parser is not None and ai_parser._provider.is_available()
              if ai_parser else False,
        "printer": printer.is_available() if printer else False,
        "time": datetime.now().isoformat(),
    })


# --------------------------------------------------------------------------- #
# Settings (runtime, persisted)
# --------------------------------------------------------------------------- #
@app.route("/api/settings", methods=["GET"])
def get_settings():
    s = rs.load()
    # Don't echo full API keys back to the browser — mask them.
    masked = dict(s)
    for k in ("gemini_api_key", "anthropic_api_key", "openai_api_key"):
        v = masked.get(k, "")
        if v:
            masked[k] = v[:4] + "…" + v[-4:] if len(v) > 8 else "****"
    return jsonify(masked)


@app.route("/api/settings", methods=["POST"])
def update_settings():
    data = request.get_json(force=True)
    # Only allow known keys — drop anything unexpected.
    allowed = {
        "ai_provider", "gemini_api_key", "gemini_model", "ollama_host", "ollama_model",
        "printer_driver", "niimbot_mac", "niimbot_label_size", "niimbot_density",
        "backup_reminder_days", "last_backup_at",
        "anthropic_api_key", "openai_api_key",
        "tunnel_type", "tunnel_name", "tunnel_port", "base_url", "last_tunnel_url",
    }
    clean = {k: v for k, v in data.items() if k in allowed}
    updated = rs.save(clean)

    # Re-init subsystems if their settings changed.
    if any(k in clean for k in ("ai_provider", "gemini_api_key", "gemini_model",
                                 "ollama_host", "ollama_model",
                                 "anthropic_api_key", "openai_api_key")):
        _init_ai()
    if any(k in clean for k in ("printer_driver", "niimbot_mac",
                                  "niimbot_label_size", "niimbot_density")):
        _init_printer()

    return jsonify({"ok": True, "settings": updated})


# --------------------------------------------------------------------------- #
# Spools
# --------------------------------------------------------------------------- #
@app.route("/api/spools", methods=["GET"])
def list_spools():
    status = request.args.get("status")
    return jsonify(_require_inventory().list_spools(status))


@app.route("/api/spools/<spool_id>", methods=["GET"])
def get_spool(spool_id: str):
    spool = _require_inventory().get_spool(spool_id)
    if not spool:
        return jsonify({"error": "Spool not found"}), 404
    return jsonify(spool)


@app.route("/api/spools", methods=["POST"])
def create_spool():
    data = request.get_json(force=True)
    try:
        def _num(key):
            v = data.get(key)
            if v is None or v == "":
                return None
            return float(v)

        spool = _require_inventory().create_spool(
            spool_id=data["spool_id"],
            brand=data["brand"],
            material=data["material"],
            color_name=data["color_name"],
            initial_net_weight_g=_num("initial_net_weight_g"),
            color_hex=data.get("color_hex"),
            filament_kind=data.get("filament_kind", "Standard"),
            product_line=data.get("product_line") or None,
            empty_spool_weight_g=_num("empty_spool_weight_g"),
            location=data.get("location", "Shelf"),
            print_setting_id=int(data["print_setting_id"]) if data.get("print_setting_id") not in (None, "") else None,
            gross_weight_g=_num("gross_weight_g"),
            purchase_price=_num("purchase_price"),
            qty=int(data.get("qty", 1)) if data.get("qty") not in (None, "") else 1,
        )
        return jsonify(spool), 201
    except KeyError as exc:
        return jsonify({"error": f"Missing field: {exc.args[0]}"}), 400
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": str(exc)}), 400


@app.route("/api/spools/<spool_id>", methods=["PATCH"])
def update_spool(spool_id: str):
    fields = request.get_json(force=True)
    if not _require_inventory().update_spool(spool_id, fields):
        return jsonify({"error": "Spool not found or no changes"}), 404
    return jsonify({"ok": True})


@app.route("/api/spools/<spool_id>", methods=["DELETE"])
def delete_spool(spool_id: str):
    """Archive a spool (soft-delete)."""
    if not _require_inventory().delete_spool(spool_id):
        return jsonify({"error": "Spool not found"}), 404
    return jsonify({"ok": True})


@app.route("/api/spools/<spool_id>/restore", methods=["POST"])
def restore_spool(spool_id: str):
    """Restore an archived spool back to active inventory."""
    inv = _require_inventory()
    spool = inv.get_spool(spool_id)
    if not spool:
        return jsonify({"error": "Spool not found"}), 404
    if spool.get("status") != "archived":
        return jsonify({"error": "Spool is not archived"}), 400
    inv.update_spool(spool_id, {"status": "active"})
    return jsonify({"ok": True})


@app.route("/api/spools/<spool_id>/permanent", methods=["DELETE"])
def permanently_delete_spool(spool_id: str):
    """Permanently remove an archived spool and its weight logs."""
    inv = _require_inventory()
    spool = inv.get_spool(spool_id)
    if not spool:
        return jsonify({"error": "Spool not found"}), 404
    if spool.get("status") != "archived":
        return jsonify({"error": "Only archived spools can be permanently deleted"}), 400
    ok = inv._repo.permanently_delete_spool(spool_id)
    if not ok:
        return jsonify({"error": "Could not delete spool"}), 500
    return jsonify({"ok": True})


@app.route("/api/spools/<spool_id>/reweigh", methods=["POST"])
def reweigh_spool(spool_id: str):
    data = request.get_json(force=True)
    try:
        updated = _require_inventory().reweigh_spool(
            spool_id, float(data["new_gross_weight_g"])
        )
        return jsonify(updated)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404
    except KeyError as exc:
        return jsonify({"error": f"Missing field: {exc.args[0]}"}), 400


# --------------------------------------------------------------------------- #
# Weight logs / print usage
# --------------------------------------------------------------------------- #
@app.route("/api/pending-spools/<spool_id>/promote", methods=["POST"])
def promote_pending_spool(spool_id: str):
    """Promote a pending spool to active after AI verification."""
    data = request.get_json(force=True)
    inv = _require_inventory()
    if not inv.get_pending_spool(spool_id):
        return jsonify({"error": "Pending spool not found"}), 404

    def _num(key):
        v = data.get(key)
        if v is None or v == "":
            return None
        return float(v)

    promoted = inv.promote_pending_spool(
        spool_id=spool_id,
        brand=data["brand"],
        material=data["material"],
        color_name=data["color_name"],
        initial_net_weight_g=_num("initial_net_weight_g"),
        color_hex=data.get("color_hex"),
        filament_kind=data.get("filament_kind", "Standard"),
        product_line=data.get("product_line") or None,
        empty_spool_weight_g=_num("empty_spool_weight_g"),
        location=data.get("location", "Shelf"),
        print_setting_id=int(data["print_setting_id"]) if data.get("print_setting_id") not in (None, "") else None,
        gross_weight_g=_num("gross_weight_g"),
    )
    if not promoted:
        return jsonify({"error": "Promotion failed"}), 500
    return jsonify(promoted), 201


@app.route("/api/spools/<spool_id>/usage", methods=["POST"])
def log_usage(spool_id: str):
    data = request.get_json(force=True)
    try:
        updated = _require_inventory().log_print_usage(
            spool_id,
            float(data["weight_used_g"]),
            data.get("project_name"),
        )
        return jsonify(updated)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except KeyError as exc:
        return jsonify({"error": f"Missing field: {exc.args[0]}"}), 400


@app.route("/api/logs", methods=["GET"])
def list_logs():
    spool_id = request.args.get("spool_id")
    return jsonify(_require_inventory().list_weight_logs(spool_id))


# --------------------------------------------------------------------------- #
# Print settings / presets
# --------------------------------------------------------------------------- #
@app.route("/api/presets", methods=["GET"])
def list_presets():
    return jsonify(_require_inventory().list_presets())


@app.route("/api/presets", methods=["POST"])
def create_preset():
    data = request.get_json(force=True)
    try:
        pid = _require_inventory().create_preset(data)
        return jsonify({"id": pid}), 201
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": str(exc)}), 400


@app.route("/api/presets/<int:preset_id>", methods=["GET"])
def get_preset(preset_id: int):
    p = _require_inventory().get_preset(preset_id)
    if not p:
        return jsonify({"error": "Preset not found"}), 404
    return jsonify(p)


@app.route("/api/presets/<int:preset_id>", methods=["PATCH", "PUT"])
def update_preset(preset_id: int):
    fields = request.get_json(force=True)
    if not _require_inventory().update_preset(preset_id, fields):
        return jsonify({"error": "Preset not found or no changes"}), 404
    return jsonify({"ok": True})


@app.route("/api/presets/<int:preset_id>", methods=["DELETE"])
def delete_preset(preset_id: int):
    if not _require_inventory().delete_preset(preset_id):
        return jsonify({"error": "Preset not found"}), 404
    return jsonify({"ok": True})


# --------------------------------------------------------------------------- #
# Shelves
# --------------------------------------------------------------------------- #
@app.route("/api/shelves", methods=["GET"])
def list_shelves():
    shelves = _require_inventory().list_shelves()
    for shelf in shelves:
        shelf["spool_count"] = len(
            _require_inventory().list_shelf_spools(shelf["shelf_id"])
        )
    return jsonify(shelves)


@app.route("/api/shelves", methods=["POST"])
def create_shelf():
    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Shelf name is required"}), 400
    try:
        shelf_id = _require_inventory().create_shelf(
            {"name": name, "description": (data.get("description") or "").strip()}
        )
        return jsonify({"shelf_id": shelf_id}), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 409


@app.route("/api/shelves/<int:shelf_id>", methods=["GET"])
def get_shelf(shelf_id: int):
    shelf = _require_inventory().get_shelf(shelf_id)
    if not shelf:
        return jsonify({"error": "Shelf not found"}), 404
    spools = _require_inventory().list_shelf_spools(shelf_id)
    return jsonify({"shelf": shelf, "spools": spools})


@app.route("/api/shelves/<int:shelf_id>", methods=["PATCH", "PUT"])
def update_shelf(shelf_id: int):
    data = request.get_json(force=True)
    fields = {
        k: (v or "").strip()
        for k, v in data.items()
        if k in ("name", "description")
    }
    try:
        if not _require_inventory().update_shelf(shelf_id, fields):
            return jsonify({"error": "Shelf not found or no changes"}), 404
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 409
    return jsonify({"ok": True})


@app.route("/api/shelves/<int:shelf_id>", methods=["DELETE"])
def delete_shelf(shelf_id: int):
    if not _require_inventory().delete_shelf(shelf_id):
        return jsonify({"error": "Shelf not found"}), 404
    return jsonify({"ok": True})


@app.route("/api/shelves/<int:shelf_id>/spools/<spool_id>", methods=["POST"])
def add_spool_to_shelf(shelf_id: int, spool_id: str):
    data = request.get_json(force=True) or {}
    try:
        _require_inventory().assign_spool_to_shelf(
            spool_id,
            shelf_id,
            row_ref=(data.get("row_ref") or "").strip() or None,
            slot_ref=(data.get("slot_ref") or "").strip() or None,
            note=(data.get("note") or "").strip() or None,
        )
        return jsonify({"ok": True})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404


@app.route("/api/shelves/<int:shelf_id>/spools/<spool_id>", methods=["DELETE"])
def remove_spool_from_shelf(shelf_id: int, spool_id: str):
    try:
        if not _require_inventory().remove_spool_from_shelf(spool_id, shelf_id):
            return jsonify({"error": "Spool not on this shelf"}), 404
        return jsonify({"ok": True})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404


@app.route("/api/shelves/by-name/<path:name>", methods=["GET"])
def get_shelf_by_name(name: str):
    shelf = _require_inventory().get_shelf_by_name(name)
    if not shelf:
        return jsonify({"error": "Shelf not found"}), 404
    spools = _require_inventory().list_shelf_spools(shelf["shelf_id"])
    return jsonify({"shelf": shelf, "spools": spools})


@app.route("/api/spools/<spool_id>/shelf", methods=["GET"])
def get_spool_shelf(spool_id: str):
    """Return the shelf a spool is assigned to, including row/slot."""
    shelf = _require_inventory().get_shelf_for_spool(spool_id)
    if not shelf:
        return jsonify({"error": "Spool not on any shelf"}), 404
    return jsonify(shelf)


@app.route("/api/spools/<spool_id>/location", methods=["PATCH"])
def update_spool_location(spool_id: str):
    """Update a spool's location and optionally place it on a named shelf."""
    data = request.get_json(force=True)
    location = (data.get("location") or "").strip()
    if not location:
        return jsonify({"error": "Location is required"}), 400
    inv = _require_inventory()
    if not inv.get_spool(spool_id):
        return jsonify({"error": "Spool not found"}), 404

    # If the location starts with a known shelf name, sync to shelf_spools.
    shelf = _find_matching_shelf(inv, location)
    if shelf:
        position = location[len(shelf["name"]):].strip()
        # Try to split position into row/slot like "Row 1 Slot 2" or "1A" or "1 A".
        row_ref, slot_ref = _parse_position(position)
        inv.assign_spool_to_shelf(
            spool_id,
            shelf["shelf_id"],
            row_ref=row_ref,
            slot_ref=slot_ref,
            update_location=False,  # already known
        )
    else:
        # No matching shelf — just update the freeform location and remove from any shelf.
        current_shelf = inv.get_shelf_for_spool(spool_id)
        if current_shelf:
            inv.remove_spool_from_shelf(spool_id, current_shelf["shelf_id"], update_location=False)

    inv.set_spool_location(spool_id, location)
    return jsonify({"ok": True, "spool_id": spool_id, "location": location})


def _find_matching_shelf(inv, location: str):
    shelves = inv.list_shelves()
    # Prefer longest name match to avoid "Shelf A" matching "Shelf A1".
    match = None
    for shelf in shelves:
        name = shelf["name"]
        if location.lower().startswith(name.lower() + " ") or location.lower() == name.lower():
            if match is None or len(name) > len(match["name"]):
                match = shelf
    return match


def _parse_position(position: str):
    """Best-effort parse of remaining text into row_ref and slot_ref."""
    if not position:
        return None, None
    parts = position.split()
    if len(parts) >= 2:
        # e.g. "Row 1 Slot 2" -> row=Row 1, slot=Slot 2
        mid = len(parts) // 2
        return " ".join(parts[:mid]) or parts[0], " ".join(parts[mid:]) or None
    return position, None


@app.route("/api/ai/models/gemini", methods=["GET"])
def list_gemini_models():
    """Fetch the list of available Gemini models from Google."""
    settings = rs.load()
    key = settings.get("gemini_api_key", "")
    if not key:
        return jsonify({"error": "No Gemini API key configured", "needs_setup": True}), 503
    url = "https://generativelanguage.googleapis.com/v1/models?key=" + key
    try:
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        models = []
        for m in data.get("models", []):
            name = m.get("name", "")
            # Keep only models that support generateContent and are Gemini family.
            if not name.startswith("models/gemini"):
                continue
            supported = m.get("supportedGenerationMethods", [])
            if "generateContent" not in supported:
                continue
            models.append({
                "id": name.replace("models/", ""),
                "display": m.get("displayName", name),
                "description": m.get("description", ""),
            })
        return jsonify({"models": models})
    except requests.HTTPError as exc:
        detail = ""
        try:
            detail = exc.response.json().get("error", {}).get("message", "")
        except Exception:
            pass
        return jsonify({"error": detail or str(exc)}), 400
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to list Gemini models")
        return jsonify({"error": str(exc)}), 500


@app.route("/api/ai/models/ollama", methods=["GET"])
def list_ollama_models():
    """Fetch the list of models available on the configured Ollama host."""
    settings = rs.load()
    host = settings.get("ollama_host") or "http://localhost:11434"
    host = host.rstrip("/")
    url = f"{host}/api/tags"
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        models = [
            {
                "id": m.get("name", ""),
                "display": m.get("name", ""),
                "description": m.get("details", {}).get("family", ""),
            }
            for m in data.get("models", [])
        ]
        return jsonify({"models": models, "host": host})
    except requests.HTTPError as exc:
        return jsonify({"error": f"Ollama host returned HTTP {exc.response.status_code}"}), 400
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to list Ollama models")
        return jsonify({"error": str(exc)}), 500


# --------------------------------------------------------------------------- #
# Brand catalogs
# --------------------------------------------------------------------------- #
@app.route("/api/catalogs", methods=["GET"])
def list_catalogs():
    from core.catalog import list_catalogs as _list
    return jsonify({"catalogs": _list()})


@app.route("/api/catalogs/<brand>", methods=["GET"])
def get_catalog(brand: str):
    from core.catalog import get_catalog as _get, search_catalog
    query = request.args.get("q", "").strip()
    if query:
        return jsonify({"entries": search_catalog(brand, query)})
    catalog = _get(brand)
    if catalog is None:
        return jsonify({"error": "Catalog not found"}), 404
    return jsonify(catalog)


@app.route("/api/catalogs/<brand>/<sku>", methods=["GET"])
def lookup_catalog_sku(brand: str, sku: str):
    from core.catalog import lookup_sku
    entry = lookup_sku(brand, sku)
    if entry is None:
        return jsonify({"error": "SKU not found"}), 404
    return jsonify(entry)


def _build_qr_payload(spool: Dict[str, Any]) -> str:
    """Build a compact QR payload for a spool label."""
    from hardware.qr_payload import build_qr_payload
    base = rs.get("base_url", "")
    return build_qr_payload(spool, base_url=base or None)


def _drive_direct_url(url: str) -> Optional[str]:
    """Convert a Google Drive share/view URL into a direct-download URL."""
    match = re.search(r"/d/([a-zA-Z0-9_-]+)", url)
    if match:
        file_id = match.group(1)
        return f"https://drive.google.com/uc?export=download&id={file_id}"
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    if "id" in qs:
        return f"https://drive.google.com/uc?export=download&id={qs['id'][0]}"
    return None


@app.route("/api/ai/extract", methods=["POST"])
def ai_extract():
    if ai_parser is None or not ai_parser._provider.is_available():
        return jsonify({"error": "AI not configured. Open Settings to set up.",
                        "needs_setup": True}), 503

    img: Optional[bytes] = None
    source = "file"

    if "image" in request.files:
        uploaded = request.files["image"]
        img = uploaded.read()
    elif request.form.get("url"):
        source = "url"
        url = request.form["url"].strip()
        direct = _drive_direct_url(url) or url
        try:
            r = requests.get(direct, timeout=30)
            if r.status_code != 200:
                return jsonify({"error": f"Could not fetch image from URL (HTTP {r.status_code})."}), 400
            img = r.content
        except Exception as exc:  # noqa: BLE001
            logger.exception("Failed to fetch image URL")
            return jsonify({"error": f"Failed to fetch image: {exc}"}), 400
    else:
        return jsonify({"error": "No image or URL provided"}), 400

    if not img:
        return jsonify({"error": "Empty image"}), 400

    # Image is kept in memory only and never written to disk.
    parsed = ai_parser.parse_spool_image(img)
    parsed["_source"] = source

    # If the AI read a structured QR payload, merge its fields first.
    qr_text = parsed.get("qr_data") or parsed.get("spool_id")
    if qr_text and isinstance(qr_text, str) and ("|" in qr_text or qr_text.startswith("FIL:")):
        from hardware.qr_payload import parse_qr_payload
        qr_fields = parse_qr_payload(qr_text)
        # QR fields are authoritative for what is encoded on the label.
        for key, value in qr_fields.items():
            if value:
                parsed[key] = value
        if "spool_id" not in parsed and qr_fields.get("spool_id"):
            parsed["spool_id"] = qr_fields["spool_id"]

    # If AI found a brand + SKU, enrich from the brand catalog when available.
    brand = parsed.get("brand")
    sku = parsed.get("sku")
    if brand and sku:
        try:
            from core.catalog import lookup_sku
            catalog_entry = lookup_sku(brand, sku)
            if catalog_entry:
                parsed["_catalog_match"] = True
                # Overwrite AI guesses with authoritative catalog data,
                # but keep AI-extracted fields it read directly if catalog lacks them.
                for key in ("product_line", "material", "filament_kind",
                            "color_name", "color_hex", "initial_net_weight_g",
                            "diameter_mm"):
                    if catalog_entry.get(key) is not None:
                        parsed[key] = catalog_entry[key]
        except Exception as exc:  # noqa: BLE001
            logger.warning("Catalog enrichment failed for %s %s: %s", brand, sku, exc)

    return jsonify(parsed)


# --------------------------------------------------------------------------- #
# Printer discovery / BLE scan
# --------------------------------------------------------------------------- #
@app.route("/api/printer/scan", methods=["GET"])
def scan_printers():
    """Scan for nearby BLE printers (Niimbot B21).

    Returns a list of {name, address, rssi} objects. Requires bleak.
    """
    try:
        from bleak import BleakScanner
    except ImportError:
        return jsonify({"error": "bleak not installed"}), 503

    import asyncio

    async def _scan():
        devices = await BleakScanner.discover(timeout=8.0)
        results = []
        for d in devices:
            name = (d.name or "").lower()
            # Niimbot devices usually advertise names containing "niimbot" or the B21 model.
            if "niimbot" in name or "b21" in name or "b1" in name:
                # RSSI may be an attribute or in metadata depending on bleak version.
                rssi = getattr(d, "rssi", None)
                if rssi is None and hasattr(d, "metadata"):
                    rssi = d.metadata.get("rssi")
                results.append({
                    "name": d.name or "Unknown",
                    "address": d.address,
                    "rssi": rssi,
                })
        return results

    try:
        found = _executor.submit(asyncio.run, _scan()).result(timeout=15.0)
        return jsonify({"printers": found})
    except Exception as exc:  # noqa: BLE001
        logger.exception("BLE scan failed")
        return jsonify({"error": str(exc)}), 500


# --------------------------------------------------------------------------- #
# Label printing
# --------------------------------------------------------------------------- #
@app.route("/api/print/<spool_id>", methods=["POST"])
def print_label(spool_id: str):
    if printer is None:
        return jsonify({"error": "Printer subsystem unavailable"}), 503
    spool = _require_inventory().get_spool(spool_id)
    if not spool:
        return jsonify({"error": "Spool not found"}), 404
    qr_payload = _build_qr_payload(spool)
    ok = printer.print_label(
        spool_id=spool["spool_id"],
        brand=spool["brand"],
        material=spool["material"],
        color_name=spool["color_name"],
        color_hex=spool.get("color_hex"),
        qr_data=qr_payload,
    )
    return jsonify({"ok": ok, "qr": qr_payload})


@app.route("/api/spools/<spool_id>/print-pending", methods=["POST"])
def print_pending_label(spool_id: str):
    """Print a blank ID+QR label for a pending spool.

    Creates the pending record if it does not already exist.
    """
    if printer is None:
        return jsonify({"error": "Printer subsystem unavailable"}), 503
    inv = _require_inventory()
    existing = inv.get_spool(spool_id)
    if existing:
        return jsonify({"error": "Spool already exists in inventory"}), 409
    inv.create_pending_spool(spool_id, source="preprint")
    ok = printer.print_blank_label(spool_id)
    return jsonify({"ok": ok, "spool_id": spool_id})


@app.route("/api/print/shelf/<path:location>", methods=["POST"])
def print_shelf_label(location: str):
    """Print a shelf/bin location QR label."""
    if printer is None:
        return jsonify({"error": "Printer subsystem unavailable"}), 503
    location = location.strip()
    if not location:
        return jsonify({"error": "Location is required"}), 400
    from hardware.qr_payload import build_shelf_qr
    base = rs.get("base_url", "")
    qr = build_shelf_qr(location, base_url=base or None)
    ok = printer.print_shelf_label(location, qr_data=qr)
    return jsonify({"ok": ok, "location": location, "qr": qr})


def _generate_spool_id(prefix: str) -> str:
    """Generate a unique spool ID with the given prefix."""
    now = datetime.now()
    date_part = f"{now.month:02d}{now.day:02d}{now.year % 100:02d}"
    # 2-digit random suffix; retry on collision up to 50 times.
    for _ in range(50):
        suffix = f"{random.randint(10, 99):02d}"
        spool_id = f"{prefix}-{date_part}-{suffix}"
        if (
            not _require_inventory().get_spool(spool_id)
            and not _require_inventory().get_pending_spool(spool_id)
        ):
            return spool_id
    # Fallback with microseconds if collisions exhausted.
    suffix = f"{now.microsecond // 10000:02d}{random.randint(10, 99):02d}"
    return f"{prefix}-{date_part}-{suffix}"


@app.route("/api/spools/batch-pending", methods=["POST"])
def create_batch_pending_spools():
    """Generate N pending spool IDs for a brand and optionally print blank labels."""
    data = request.get_json(force=True)
    try:
        quantity = int(data.get("quantity", 0))
    except (TypeError, ValueError):
        quantity = 0
    if quantity < 1 or quantity > 50:
        return jsonify({"error": "Quantity must be between 1 and 50"}), 400

    prefix = data.get("prefix", "FIL").strip().upper() or "FIL"
    if not prefix or len(prefix) > 10:
        return jsonify({"error": "Invalid prefix"}), 400

    print_labels = bool(data.get("print_labels", True))
    if print_labels and printer is None:
        return jsonify({"error": "Printer subsystem unavailable"}), 503

    inv = _require_inventory()
    created: list[str] = []
    failed_prints: list[str] = []
    for _ in range(quantity):
        spool_id = _generate_spool_id(prefix)
        # get_pending_spool should be None, but guard anyway.
        if inv.get_spool(spool_id) or inv.get_pending_spool(spool_id):
            spool_id = _generate_spool_id(prefix)
        inv.create_pending_spool(spool_id, source="batch")
        created.append(spool_id)
        if print_labels:
            ok = printer.print_blank_label(spool_id)
            if not ok:
                failed_prints.append(spool_id)

    return jsonify({
        "created": created,
        "count": len(created),
        "failed_prints": failed_prints,
    }), 201


@app.route("/api/pending-spools/<spool_id>", methods=["DELETE"])
def delete_pending_spool(spool_id: str):
    """Remove a pending label that was misprinted or skipped."""
    ok = _require_inventory().delete_pending_spool(spool_id)
    if not ok:
        return jsonify({"error": "Pending spool not found"}), 404
    return jsonify({"ok": True})


@app.route("/api/pending-spools", methods=["GET"])
def list_pending_spools():
    return jsonify(_require_inventory().list_pending_spools())


@app.route("/api/pending-spools", methods=["POST"])
def create_pending_spool():
    data = request.get_json(force=True)
    spool_id = data.get("spool_id", "").strip()
    if not spool_id:
        return jsonify({"error": "spool_id is required"}), 400
    if _require_inventory().get_spool(spool_id):
        return jsonify({"error": "Spool already exists"}), 409
    if not _require_inventory().create_pending_spool(spool_id):
        return jsonify({"error": "Spool ID already reserved"}), 409
    return jsonify({"ok": True, "spool_id": spool_id}), 201


# --------------------------------------------------------------------------- #
# Backup / restore
# --------------------------------------------------------------------------- #
@app.route("/api/backup/export", methods=["GET"])
def backup_export():
    """Download the current SQLite database file."""
    if db is None:
        return jsonify({"error": "Database not ready"}), 503
    rs.set_one("last_backup_at", datetime.now().isoformat())
    return send_file(
        str(config.DATABASE_PATH),
        as_attachment=True,
        download_name=f"filament_backup_{datetime.now():%Y%m%d_%H%M}.db",
    )


@app.route("/api/backup/import", methods=["POST"])
def backup_import():
    """Replace the database from an uploaded .db file."""
    if db is None:
        return jsonify({"error": "Database not ready"}), 503
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400
    f = request.files["file"]
    if not f.filename.endswith(".db"):
        return jsonify({"error": "File must be a .db file"}), 400

    max_size = 100 * 1024 * 1024  # 100 MB
    f.seek(0, os.SEEK_END)
    size = f.tell()
    f.seek(0)
    if size > max_size:
        return jsonify({"error": "Upload too large (max 100 MB)."}), 413
    if size < 16:
        return jsonify({"error": "File too small to be a SQLite database."}), 400

    # Validate SQLite header.
    header = f.read(16)
    f.seek(0)
    if not header.startswith(b"SQLite format 3\x00"):
        return jsonify({"error": "Invalid SQLite database header."}), 400

    temp_path = Path(tempfile.gettempdir()) / f"filament_import_{datetime.now():%Y%m%d_%H%M%S_%f}.db"
    try:
        f.save(str(temp_path))
        # Probe required tables before replacing live DB.
        probe = sqlite3.connect(str(temp_path))
        probe.row_factory = sqlite3.Row
        tables = {
            row["name"]
            for row in probe.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        required = {"spools", "print_settings", "weight_logs"}
        if not required.issubset(tables):
            return jsonify({"error": f"Missing required tables: {required - tables}"}), 400
        probe.close()

        # Backup current DB, then replace.
        db.disconnect()
        backup_path = Path(str(config.DATABASE_PATH)).with_suffix(
            f".db.pre_import_{datetime.now():%Y%m%d_%H%M%S}"
        )
        shutil.copy2(str(config.DATABASE_PATH), str(backup_path))
        shutil.move(str(temp_path), str(config.DATABASE_PATH))
        db.connect()
        db.initialise()
        rs.set_one("last_backup_at", datetime.now().isoformat())
        return jsonify({"ok": True})
    except Exception as exc:  # noqa: BLE001
        logger.exception("Backup import failed")
        return jsonify({"error": str(exc)}), 500
    finally:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)


# --------------------------------------------------------------------------- #
# Invoices
# --------------------------------------------------------------------------- #

@app.route("/api/invoices", methods=["GET", "POST"])
def invoices():
    if request.method == "GET":
        invoices_list = db.list_invoices()
        return jsonify(invoices_list)

    payload = request.get_json(force=True)
    invoice = payload.get("invoice", {})
    items = payload.get("items", [])
    if not invoice.get("customer_name"):
        return jsonify({"error": "customer_name is required"}), 400
    if not items:
        return jsonify({"error": "At least one item is required"}), 400

    # Generate number if not provided
    inv_num = invoice.get("invoice_number", "")
    if not inv_num:
        inv_num = _generate_invoice_number()
        # Ensure uniqueness by retrying a few times
        for _ in range(5):
            existing = db._conn.execute(
                "SELECT 1 FROM invoices WHERE invoice_number = ?", (inv_num,)
            ).fetchone()
            if not existing:
                break
            inv_num = _generate_invoice_number()
        invoice["invoice_number"] = inv_num

    invoice_data = {
        "invoice_number": invoice.get("invoice_number", inv_num),
        "customer_name": invoice.get("customer_name", ""),
        "customer_email": invoice.get("customer_email", ""),
        "customer_address": invoice.get("customer_address", ""),
        "due_date": invoice.get("due_date", ""),
        "subtotal": float(invoice.get("subtotal", 0)),
        "markup_pct": float(invoice.get("markup_pct", 0)),
        "markup_amount": float(invoice.get("markup_amount", 0)),
        "total": float(invoice.get("total", 0)),
        "status": invoice.get("status", "draft"),
        "notes": invoice.get("notes", ""),
    }

    item_rows = []
    for item in items:
        item_rows.append({
            "spool_id": item.get("spool_id") or None,
            "description": item.get("description", ""),
            "quantity": int(item.get("quantity", 1)),
            "unit": float(item.get("unit", 0)),
            "amount": float(item.get("amount", 0)),
        })

    try:
        invoice_id = db.create_invoice(invoice_data, item_rows)
        return jsonify({"ok": True, "invoice_id": invoice_id, "invoice_number": invoice_data["invoice_number"]})
    except Exception as exc:  # noqa: BLE001
        logger.exception("Create invoice failed")
        return jsonify({"error": str(exc)}), 500


@app.route("/api/invoices/<int:invoice_id>", methods=["GET", "DELETE"])
def invoice_detail(invoice_id):
    if request.method == "GET":
        inv = db.get_invoice(invoice_id)
        if not inv:
            return jsonify({"error": "Invoice not found"}), 404
        items = db.list_invoice_items(invoice_id)
        return jsonify({"invoice": inv, "items": items})

    if request.method == "DELETE":
        ok = db.delete_invoice(invoice_id)
        return jsonify({"ok": ok})


# --------------------------------------------------------------------------- #
# Products
# --------------------------------------------------------------------------- #

@app.route("/api/products", methods=["GET", "POST"])
def products():
    if request.method == "GET":
        return jsonify(db.list_products())

    payload = request.get_json(force=True)
    product = payload.get("product", {})
    materials = payload.get("materials", [])
    if not product.get("name"):
        return jsonify({"error": "Product name is required"}), 400
    if not materials:
        return jsonify({"error": "At least one material is required"}), 400

    product_data = {
        "name": product.get("name", ""),
        "description": product.get("description", ""),
        "notes": product.get("notes", ""),
        "filament_margin": float(product.get("filament_margin", 2)),
        "electricity_margin": float(product.get("electricity_margin", 1.5)),
        "electricity_rate": float(product.get("electricity_rate", 15)),
        "filament_cost": float(product.get("filament_cost", 0)),
        "electricity_cost": float(product.get("electricity_cost", 0)),
        "packaging_cost": float(product.get("packaging_cost", 0)),
        "raw_material_cost": float(product.get("raw_material_cost", 0)),
        "computed_cost": float(product.get("computed_cost", 0)),
        "actual_cost": float(product.get("actual_cost", 0)) if product.get("actual_cost") is not None else None,
        "total_print_hours": float(product.get("total_print_hours", 0)),
        "total_grams": float(product.get("total_grams", 0)),
    }

    material_rows = []
    for m in materials:
        material_rows.append({
            "spool_id": m.get("spool_id", ""),
            "grams_used": float(m.get("grams_used", 0)),
            "print_hours": float(m.get("print_hours", 0)),
        })

    try:
        extras = payload.get("extras", [])
        extra_rows = []
        for e in extras:
            extra_rows.append({
                "description": e.get("description", ""),
                "cost": float(e.get("cost", 0)),
            })
        product_id = db.create_product(product_data, material_rows, extra_rows)
        return jsonify({"ok": True, "product_id": product_id})
    except Exception as exc:  # noqa: BLE001
        logger.exception("Create product failed")
        return jsonify({"error": str(exc)}), 500


@app.route("/api/products/<int:product_id>", methods=["GET", "PUT", "DELETE"])
def product_detail(product_id):
    if request.method == "GET":
        prod = db.get_product(product_id)
        if not prod:
            return jsonify({"error": "Product not found"}), 404
        materials = db.get_product_materials(product_id)
        extras = db.get_product_extras(product_id)
        return jsonify({"product": prod, "materials": materials, "extras": extras})

    if request.method == "PUT":
        payload = request.get_json(force=True)
        fields = payload.get("product", {})
        materials = payload.get("materials")
        extras = payload.get("extras")

        # If full materials/extras are passed, recalc derived costs
        if materials is not None and isinstance(materials, list):
            fm = fields.get("filament_margin", payload.get("filament_margin", 2))
            em = fields.get("electricity_margin", payload.get("electricity_margin", 1.5))
            er = fields.get("electricity_rate", payload.get("electricity_rate", 15))
            pc = fields.get("packaging_cost", payload.get("packaging_cost", 0))

            total_filament = 0.0
            total_elec = 0.0
            total_grams = 0.0
            total_hours = 0.0
            for m in materials:
                if not m.get("spool_id"):
                    continue
                spool = db.get_spool(m["spool_id"])
                price = (spool or {}).get("purchase_price", 0) or 0
                net = (spool or {}).get("initial_net_weight_g", 1000) or 1000
                grams = float(m.get("grams_used", 0) or 0)
                hours = float(m.get("print_hours", 0) or 0)
                cost_per_g = price / net if price > 0 else 0
                filament = cost_per_g * grams * fm
                elec = (er * hours) * em
                total_filament += filament
                total_elec += elec
                total_grams += grams
                total_hours += hours

            extras_list = extras if isinstance(extras, list) else []
            total_extras = sum(float((e or {}).get("cost", 0) or 0) for e in extras_list)
            raw = total_filament + total_elec + float(pc) + total_extras
            computed = raw * 2

            fields["filament_cost"] = round(total_filament, 4)
            fields["electricity_cost"] = round(total_elec, 4)
            fields["raw_material_cost"] = round(raw, 4)
            fields["computed_cost"] = round(computed, 4)
            fields["total_grams"] = round(total_grams, 4)
            fields["total_print_hours"] = round(total_hours, 4)

        # Compute online_cost from actual_cost + platform_fee_percent
        # Need to fetch existing product if values aren't being updated in this request
        actual_cost = fields.get("actual_cost")
        platform_fee = fields.get("platform_fee_percent")
        
        # If actual_cost is being set to null/blank, clear online_cost too
        if "actual_cost" in fields and (actual_cost is None or actual_cost == ""):
            fields["online_cost"] = None
        elif actual_cost is not None:
            # Need platform_fee_percent — use provided one or fetch existing
            if platform_fee is not None:
                fee_pct = float(platform_fee)
            else:
                existing = db.get_product(product_id)
                fee_pct = existing.get("platform_fee_percent", 0) if existing else 0
            online = float(actual_cost) * (1 + fee_pct / 100)
            fields["online_cost"] = round(online, 4)
        elif platform_fee is not None:
            # Only platform fee changed — recalc from existing actual_cost
            existing = db.get_product(product_id)
            existing_actual = existing.get("actual_cost") if existing else None
            if existing_actual is not None:
                online = float(existing_actual) * (1 + float(platform_fee) / 100)
                fields["online_cost"] = round(online, 4)
            else:
                fields["online_cost"] = None

        ok = db.update_product(product_id, fields, materials=materials, extras=extras)
        return jsonify({"ok": ok})

    if request.method == "DELETE":
        ok = db.delete_product(product_id)
        return jsonify({"ok": ok})


# --------------------------------------------------------------------------- #
# Machines
# --------------------------------------------------------------------------- #

@app.route("/api/machines", methods=["GET", "POST"])
def machines():
    if request.method == "GET":
        machine_list = db.list_machines()
        for m in machine_list:
            m["slots_data"] = db.get_machine_slots(m["machine_id"])
        return jsonify(machine_list)

    payload = request.get_json(force=True)
    name = payload.get("name", "").strip()
    brand = payload.get("brand", "").strip()
    model = payload.get("model", "").strip()
    slots = int(payload.get("slots", 4))
    if not name or not brand or not model:
        return jsonify({"error": "name, brand, and model are required"}), 400
    try:
        mid = db.create_machine(name, brand, model, slots)
        return jsonify({"ok": True, "machine_id": mid})
    except Exception as exc:
        logger.exception("Create machine failed")
        return jsonify({"error": str(exc)}), 500


@app.route("/api/machines/<int:machine_id>", methods=["GET", "PUT", "DELETE"])
def machine_detail(machine_id):
    if request.method == "GET":
        m = db.get_machine(machine_id)
        if not m:
            return jsonify({"error": "Machine not found"}), 404
        m["slots_data"] = db.get_machine_slots(machine_id)
        return jsonify(m)

    if request.method == "PUT":
        payload = request.get_json(force=True)
        fields = payload.get("machine", {})
        ok = db.update_machine(machine_id, fields)
        return jsonify({"ok": ok})

    if request.method == "DELETE":
        ok = db.delete_machine(machine_id)
        return jsonify({"ok": ok})


@app.route("/api/machines/<int:machine_id>/slots/<int:slot_number>", methods=["PUT"])
def assign_slot(machine_id, slot_number):
    payload = request.get_json(force=True)
    new_spool_id = payload.get("spool_id")
    if new_spool_id == "":
        new_spool_id = None

    # Get current slot to check if there's a spool being replaced
    slots = db.get_machine_slots(machine_id)
    current_slot = next((s for s in slots if s["slot_number"] == slot_number), None)
    old_spool_id = current_slot.get("spool_id") if current_slot else None

    ok = db.assign_spool_to_slot(machine_id, slot_number, new_spool_id)

    # When assigning: save current location as home_location, set location to "In [Printer]"
    if new_spool_id:
        machine = db.get_machine(machine_id)
        if machine:
            spool = db.get_spool(new_spool_id)
            if spool and not spool.get("home_location"):
                db.update_spool(new_spool_id, {"home_location": spool.get("location", "Shelf")})
            db.update_spool(new_spool_id, {"location": f"In {machine['name']}"})

    # When clearing: restore home_location if tracked
    if not new_spool_id and old_spool_id:
        spool = db.get_spool(old_spool_id)
        if spool and spool.get("home_location"):
            db.update_spool(old_spool_id, {"location": spool["home_location"]})

    return jsonify({"ok": ok})


# --------------------------------------------------------------------------- #
# Public shareable views (scannable from phone camera)
# --------------------------------------------------------------------------- #
import runtime_settings as _rs

@app.route("/spool/<spool_id>")
def public_spool(spool_id: str):
    """Simple HTML page showing spool info when scanned by phone camera."""
    spool = inventory.get_spool(spool_id) if inventory else None
    if not spool:
        return """<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Spool Not Found</title>
<style>body{font-family:system-ui,sans-serif;padding:2rem;text-align:center;color:#64748b}h1{color:#ef4444}</style></head><body><h1>Spool not found</h1><p>This spool may have been deleted or the ID is incorrect.</p></body></html>""", 404

    pct = spool.get("percent_remaining", 0)
    bar_color = "#ef4444" if pct <= 10 else "#f59e0b" if pct <= 25 else "#22c55e"
    price = spool.get("purchase_price")
    price_line = f"<p><strong>Price:</strong> ₱{price:,.2f}</p>" if price else ""
    # Fetch shelf info if the spool is on a shelf
    shelf_info = None
    if inventory:
        try:
            shelf_info = inventory.get_shelf_for_spool(spool_id)
        except Exception:
            pass
    
    shelf_html = ""
    if shelf_info:
        position = ""
        if shelf_info.get("row_ref"):
            position += f"Row {shelf_info['row_ref']} "
        if shelf_info.get("slot_ref"):
            position += f"Slot {shelf_info['slot_ref']}"
        position = position.strip()
        shelf_html = f"""
    <div class="shelf-badge">
      <span class="shelf-icon">📍</span>
      <div>
        <p class="shelf-name">{shelf_info['name']}</p>
        <p class="shelf-position">{position}</p>
      </div>
    </div>"""
    else:
        shelf_html = f"""
    <div class="shelf-badge">
      <span class="shelf-icon">📍</span>
      <div>
        <p class="shelf-name">{spool.get('location','Shelf')}</p>
      </div>
    </div>"""
    
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{spool["spool_id"]}</title>
<style>
body{{font-family:system-ui,-apple-system,sans-serif;margin:0;padding:1rem;background:#f8fafc;color:#1e293b}}
.card{{max-width:420px;margin:2rem auto;background:#fff;border-radius:16px;padding:1.5rem;box-shadow:0 1px 3px rgba(0,0,0,.1)}}
.swatch{{width:64px;height:64px;border-radius:50%;display:inline-block;margin-bottom:1rem;border:3px solid #e2e8f0}}
.brand{{margin:0;font-size:.9rem;color:#64748b;font-weight:400;letter-spacing:.02em}}
.material-kind{{margin:.25rem 0 0;font-size:1rem;color:#475569;font-weight:500}}
.color-name{{margin:.5rem 0 0;font-size:1.75rem;font-weight:700;color:#1e293b;line-height:1.2}}
.spool-id{{margin:.25rem 0 1.5rem;font-size:.85rem;color:#94a3b8;font-family:ui-monospace,SFMono-Regular,Menlo,monospace}}
.bar{{height:10px;border-radius:5px;background:#e2e8f0;overflow:hidden;margin:.75rem 0}}
.bar-fill{{height:100%;background:{bar_color};width:{pct}%}}
.remaining{{margin:0;font-size:1.1rem;font-weight:600;color:#1e293b}}
.remaining-detail{{margin:.25rem 0 0;font-size:.9rem;color:#64748b}}
.shelf-badge{{display:flex;align-items:center;gap:.75rem;background:#f1f5f9;border-radius:12px;padding:1rem;margin:1.5rem 0}}
.shelf-icon{{font-size:1.5rem}}
.shelf-name{{margin:0;font-size:1.1rem;font-weight:600;color:#1e293b}}
.shelf-position{{margin:.15rem 0 0;font-size:.85rem;color:#64748b}}
.price{{margin:.75rem 0;font-size:1.1rem;color:#1a7f37;font-weight:600}}
.status{{display:inline-block;padding:.25rem .75rem;border-radius:999px;font-size:.75rem;font-weight:600;margin-top:.5rem}}
.status-active{{background:#dcfce7;color:#166534}}
.status-empty{{background:#fee2e2;color:#991b1b}}
.status-archived{{background:#f3f4f6;color:#374151}}
</style></head><body>
<div class="card">
  <center><span class="swatch" style="background:{spool.get("color_hex","#94a3b8")}"></span></center>
  <center><p class="brand">{spool["brand"]} {spool.get("product_line","")}</p></center>
  <center><p class="material-kind">{spool["material"]} · {spool.get("filament_kind","Standard")}</p></center>
  <center><p class="color-name">{spool["color_name"]}</p></center>
  <center><p class="spool-id">{spool["spool_id"]}</p></center>
  {shelf_html}
  <div style="margin:1.5rem 0">
    <p class="remaining">{spool["current_net_weight_g"]:.0f}g remaining</p>
    <div class="bar"><div class="bar-fill"></div></div>
    <p class="remaining-detail">{pct:.0f}% · {spool["current_net_weight_g"]:.0f}g / {spool["initial_net_weight_g"]:.0f}g</p>
  </div>
  {price_line}
  <span class="status status-{spool.get("status","active")}">{spool.get("status","active").upper()}</span>
</div>
</body></html>"""


@app.route("/shelf/<path:location>")
def public_shelf(location: str):
    """Simple HTML page showing shelf spools when scanned by phone camera."""
    if inventory is None:
        return """<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Error</title>
<style>body{font-family:system-ui,sans-serif;padding:2rem;text-align:center;color:#64748b}h1{color:#ef4444}</style></head><body><h1>Service unavailable</h1></body></html>""", 503

    from urllib.parse import unquote
    loc = unquote(location)
    shelf = inventory._repo.get_shelf_by_name(loc)
    if not shelf:
        # Try to find any shelf whose name starts with the given location
        shelves = inventory.list_shelves()
        for s in shelves:
            if s["name"].lower().startswith(loc.lower()):
                shelf = s
                break
    if not shelf:
        return """<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Shelf Not Found</title>
<style>body{font-family:system-ui,sans-serif;padding:2rem;text-align:center;color:#64748b}h1{color:#ef4444}</style></head><body><h1>Shelf not found</h1><p>No shelf matches this QR code.</p></body></html>""", 404

    spools = inventory.list_shelf_spools(shelf["shelf_id"])
    rows_html = ""
    if not spools:
        rows_html = "<p style=\"color:#64748b\">No spools on this shelf.</p>"
    else:
        rows_html = "<table style='width:100%;border-collapse:collapse;'>"
        rows_html += "<thead><tr><th style='text-align:left;padding:8px;border-bottom:1px solid #e2e8f0;'>Spool</th><th style='text-align:left;padding:8px;border-bottom:1px solid #e2e8f0;'>Brand / Material</th><th style='text-align:left;padding:8px;border-bottom:1px solid #e2e8f0;'>Color</th><th style='text-align:left;padding:8px;border-bottom:1px solid #e2e8f0;'>Remaining</th></tr></thead><tbody>"
        for s in spools:
            pct = s.get("percent_remaining", 0)
            bar_color = "#ef4444" if pct <= 10 else "#f59e0b" if pct <= 25 else "#22c55e"
            rows_html += f"""<tr>
<td style="padding:8px;border-bottom:1px solid #f1f5f9;"><strong>{s["spool_id"]}</strong><br><span style="font-size:.8rem;color:#64748b">{s.get("row_ref","—")} / {s.get("slot_ref","—")}</span></td>
<td style="padding:8px;border-bottom:1px solid #f1f5f9;">{s["brand"]} {s.get("product_line","")}<br><span style="font-size:.8rem;color:#64748b">{s["material"]}</span></td>
<td style="padding:8px;border-bottom:1px solid #f1f5f9;"><span style="display:inline-block;width:16px;height:16px;border-radius:50%;background:{s.get("color_hex","#94a3b8")};vertical-align:middle;margin-right:4px;"></span>{s["color_name"]}</td>
<td style="padding:8px;border-bottom:1px solid #f1f5f9;"><div style="height:6px;border-radius:3px;background:#e2e8f0;overflow:hidden;"><div style="height:100%;background:{bar_color};width:{pct}%"></div></div><span style="font-size:.8rem;color:#64748b">{s["current_net_weight_g"]:.1f}g ({pct:.0f}%)</span></td>
</tr>"""
        rows_html += "</tbody></table>"

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{shelf["name"]}</title>
<style>
body{{font-family:system-ui,-apple-system,sans-serif;margin:0;padding:1rem;background:#f8fafc;color:#1e293b}}
.card{{max-width:600px;margin:2rem auto;background:#fff;border-radius:12px;padding:1.5rem;box-shadow:0 1px 3px rgba(0,0,0,.1)}}
h1{{margin:0 0 .25rem;font-size:1.25rem}}
h2{{margin:0 0 1rem;font-size:1rem;color:#64748b;font-weight:400}}
.badge{{display:inline-block;padding:2px 10px;border-radius:999px;background:#e0f2fe;color:#0369a1;font-size:.8rem;margin-bottom:1rem}}
</style></head><body>
<div class="card">
  <span class="badge">Shelf</span>
  <h1>{shelf["name"]}</h1>
  <h2>{shelf.get("description","No description")}</h2>
  <p style="color:#475569;margin:0 0 1rem;"><strong>{len(spools)}</strong> spool(s) on this shelf</p>
  {rows_html}
</div>
</body></html>"""


# --------------------------------------------------------------------------- #
# Frontend SPA
# --------------------------------------------------------------------------- #
@app.route("/")
def index():
    resp = send_from_directory("static", "index.html")
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


if __name__ == "__main__":
    app.run(host=config.HOST, port=config.PORT, debug=config.DEBUG)