"""Runtime settings — persisted to settings.json so user choices survive restarts.

This is separate from config.py which holds static defaults / env vars.
The user-facing Settings tab writes here; the app reads here at startup
to decide which AI provider, printer, etc. to initialise.

Stays modular: if settings.json is missing or corrupt, the app falls
back to config.py defaults and keeps running.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict

from config import BASE_DIR

logger = logging.getLogger(__name__)

SETTINGS_PATH = BASE_DIR / "settings.json"

# Default runtime settings — used when no settings.json exists.
_DEFAULTS: Dict[str, Any] = {
    "ai_provider": "none",        # "none" | "gemini" | "ollama" | "claude" | "openai"
    "gemini_api_key": "",         # Google AI Studio API key
    "gemini_model": "gemini-3.6-flash",  # model name passed to Gemini API
    "ollama_host": "http://localhost:11434",
    "ollama_model": "minicpm-v",
    "printer_driver": "image",    # "image" | "niimbot"
    "niimbot_mac": "",
    "niimbot_label_size": "50x30",  # "50x30" landscape or "30x50" portrait
    "niimbot_density": 3,           # 1-5
    "tunnel_type": "",          # "cloudflared" | "ngrok" | ""
    "tunnel_name": "filament",  # cloudflared tunnel name
    "tunnel_port": "5001",      # local port to tunnel
    "base_url": "",             # public URL (auto-filled or manual)
    "last_tunnel_url": "",      # last known tunnel URL
    "backup_reminder_days": 7,    # 0 = off
    "last_backup_at": None,       # ISO timestamp
}

_cache: Dict[str, Any] | None = None


def load() -> Dict[str, Any]:
    """Load settings from disk, merged over defaults. Cached in memory."""
    global _cache
    if _cache is not None:
        return _cache

    data = dict(_DEFAULTS)
    if SETTINGS_PATH.exists():
        try:
            data.update(json.loads(SETTINGS_PATH.read_text(encoding="utf-8")))
        except Exception as exc:  # noqa: BLE001
            logger.warning("settings.json corrupt, using defaults: %s", exc)
    _cache = data
    return data


def save(new_settings: Dict[str, Any]) -> Dict[str, Any]:
    """Merge new_settings over current, persist, refresh cache, return result."""
    global _cache
    current = load()
    current.update(new_settings)
    _cache = current
    try:
        SETTINGS_PATH.write_text(
            json.dumps(current, indent=2), encoding="utf-8"
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to save settings.json: %s", exc)
    return current


def get(key: str, default: Any = None) -> Any:
    return load().get(key, default)


def set_one(key: str, value: Any) -> Dict[str, Any]:
    return save({key: value})