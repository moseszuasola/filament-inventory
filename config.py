"""Central configuration for the Filament Inventory System.

All tunable values live here so modules never hardcode config. Swapping
a provider (AI, DB, printer) only requires editing this file.
"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# --------------------------------------------------------------------------- #
# Database
# --------------------------------------------------------------------------- #
DATABASE_PATH = Path(os.getenv("FILAMENT_DB", BASE_DIR / "filament_inventory.db"))

# --------------------------------------------------------------------------- #
# AI Provider  (Strategy Pattern — swap by editing this string)
#   - "ollama"   -> local/cloud Ollama vision model (default, no extra cost)
#   - "claude"   -> Anthropic Claude (future)
#   - "openai"   -> OpenAI GPT-4o vision (future)
# --------------------------------------------------------------------------- #
AI_PROVIDER = os.getenv("FILAMENT_AI_PROVIDER", "ollama")

# Ollama settings
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "minicpm-v")

# Future providers — keys read from env when their provider is selected
CLAUDE_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

# --------------------------------------------------------------------------- #
# Hardware / Printer
# --------------------------------------------------------------------------- #
# Which printer driver to use: "niimbot" | "image" | "none"
PRINTER_DRIVER = os.getenv("FILAMENT_PRINTER", "image")

# Niimbot B21 BLE settings
NIIMBOT_MAC = os.getenv("NIIMBOT_MAC", "")  # e.g. "AA:BB:CC:DD:EE:FF"

# --------------------------------------------------------------------------- #
# Application
# --------------------------------------------------------------------------- #
HOST = os.getenv("FILAMENT_HOST", "0.0.0.0")
PORT = int(os.getenv("FILAMENT_PORT", "5001"))  # 5000 often used by macOS AirPlay
DEBUG = os.getenv("FILAMENT_DEBUG", "1") == "1"

# Default empty spool tare weight (grams)
DEFAULT_TARE_WEIGHT_G = 200.0