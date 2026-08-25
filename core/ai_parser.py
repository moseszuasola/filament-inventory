"""Vision AI metadata extraction (Bridge to the AI provider layer).

This module is a thin bridge: it asks the configured AI provider to extract
spool metadata from a photo and returns normalised fields. The actual AI
call lives in `ai/` so swapping Ollama for Claude/OpenAI never touches this file.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional

from ai.base_provider import BaseAIProvider

logger = logging.getLogger(__name__)


# The prompt we send to the vision model. Kept here so it's easy to tune.
EXTRACTION_PROMPT = (
    "You are looking at a 3D printer filament spool label. "
    "A QR code is on the label. The QR code text has the format: "
    "FIL:<spool_id>|B:<brand>|M:<material>|C:<color> (e.g. FIL:PM-080526-77|B:Polymaker|M:PLA|C:Red). "
    "Read the QR code first. Then extract any additional metadata you can see. "
    "Respond with strict JSON (no prose):\n"
    '{"spool_id": string, "sku": string or null, "brand": string, '
    '"product_line": string or null, "material": string, "color_name": string, '
    '"filament_kind": string or null, "color_hex": string or null, '
    '"initial_net_weight_g": number, "empty_spool_weight_g": number or null}\n'
    "sku is the manufacturer's product code (e.g. PA12005, 3D8501751000). "
    "product_line is the sub-brand/family (e.g. PolyLite, PolySonic, Panchroma, PolyMax). "
    "filament_kind is the finish/texture: Standard, Matte, Silk, Transparent/Clear, "
    "Glow in the Dark, Wood, Carbon Fiber, Marble, Metallic, Glitter, "
    "Rainbow/Multicolor, Dual-Color, Temperature-Change, Sandstone, or Frosted. "
    "Use null for any field you cannot read. "
    "initial_net_weight_g is the filament weight printed on the label "
    "(e.g. 1000), not the total weight. Respond with JSON only."
)


class AIParser:
    """Wraps an AI provider to produce normalised spool metadata."""

    def __init__(self, provider: BaseAIProvider) -> None:
        self._provider = provider

    def parse_spool_image(self, image_bytes: bytes) -> Dict[str, Any]:
        """Send an image to the AI provider and return parsed fields.

        On any failure returns a dict with an `error` key so the caller can
        show a useful message — never crashes the app.
        """
        try:
            raw = self._provider.describe_image(image_bytes, EXTRACTION_PROMPT)
            parsed = self._coerce_response(raw)
            if not parsed:
                return {"error": "AI could not read the label. Try a clearer photo or fill manually."}
            return parsed
        except Exception as exc:  # noqa: BLE001
            logger.error("AI parser failed: %s", exc)
            return {"error": str(exc)}

    # ------------------------------------------------------------------ #
    @staticmethod
    def _coerce_response(raw: str) -> Dict[str, Any]:
        """Best-effort parse of the model's text into a dict."""
        if not raw:
            return {}
        # Strip markdown code fences if the model wrapped its JSON.
        text = raw.strip()
        if text.startswith("```"):
            text = text.split("```", 2)[1]
            if text.lower().startswith("json"):
                text = text[4:]
            text = text.strip()

        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            logger.warning("AI returned non-JSON: %s", raw[:200])
            return {}

        # Normalise / cast known fields.
        out: Dict[str, Any] = {}
        if "spool_id" in data and data["spool_id"]:
            out["spool_id"] = str(data["spool_id"]).strip()
        if "sku" in data and data["sku"]:
            out["sku"] = str(data["sku"]).strip().upper()
        if "brand" in data and data["brand"]:
            out["brand"] = str(data["brand"]).strip()
        if "product_line" in data and data["product_line"]:
            out["product_line"] = str(data["product_line"]).strip()
        if "material" in data and data["material"]:
            out["material"] = str(data["material"]).strip().upper()
        if "color_name" in data and data["color_name"]:
            out["color_name"] = str(data["color_name"]).strip()
        if "filament_kind" in data and data["filament_kind"]:
            out["filament_kind"] = str(data["filament_kind"]).strip()
        if data.get("color_hex"):
            out["color_hex"] = str(data["color_hex"]).strip()
        if data.get("initial_net_weight_g") is not None:
            try:
                out["initial_net_weight_g"] = float(data["initial_net_weight_g"])
            except (TypeError, ValueError):
                pass
        if data.get("empty_spool_weight_g") is not None:
            try:
                out["empty_spool_weight_g"] = float(data["empty_spool_weight_g"])
            except (TypeError, ValueError):
                pass
        return out