"""Ollama vision provider — default, runs locally or on a cloud Ollama instance.

Uses the standard Ollama REST API (/api/chat with images). No external
Python deps beyond `requests` (fallback to urllib if requests is absent).

Models worth trying (set via OLLAMA_VISION_MODEL in config.py):
  - minicpm-v   (small, fast, good OCR for labels)
  - llava       (classic vision model)
  - llama3.2-vision
"""

from __future__ import annotations

import base64
import json
import logging
import urllib.request
import urllib.error
from typing import Optional

from ai.base_provider import BaseAIProvider
from config import OLLAMA_HOST, OLLAMA_VISION_MODEL

logger = logging.getLogger(__name__)

try:
    import requests  # type: ignore

    _HAS_REQUESTS = True
except ImportError:  # pragma: no cover
    _HAS_REQUESTS = False


class OllamaProvider(BaseAIProvider):
    """Talks to an Ollama server running a vision-capable model."""

    def __init__(
        self,
        host: str = OLLAMA_HOST,
        model: str = OLLAMA_VISION_MODEL,
    ) -> None:
        self._host = host.rstrip("/")
        self._model = model

    # ------------------------------------------------------------------ #
    def describe_image(self, image_bytes: bytes, prompt: str) -> str:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        if _HAS_REQUESTS:
            return self._with_requests(b64, prompt)
        return self._with_urllib(b64, prompt)

    def is_available(self) -> bool:
        url = f"{self._host}/api/tags"
        try:
            if _HAS_REQUESTS:
                resp = requests.get(url, timeout=5)
                return resp.status_code == 200
            with urllib.request.urlopen(url, timeout=5) as r:
                return r.status == 200
        except Exception as exc:  # noqa: BLE001
            logger.warning("Ollama unavailable at %s: %s", self._host, exc)
            return False

    # ------------------------------------------------------------------ #
    def _payload(self, b64_image: str, prompt: str) -> dict:
        return {
            "model": self._model,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [b64_image],
                }
            ],
            "stream": False,
            "options": {"temperature": 0.1},
        }

    def _with_requests(self, b64_image: str, prompt: str) -> str:
        url = f"{self._host}/api/chat"
        resp = requests.post(url, json=self._payload(b64_image, prompt), timeout=120)
        resp.raise_for_status()
        data = resp.json()
        return data.get("message", {}).get("content", "")

    def _with_urllib(self, b64_image: str, prompt: str) -> str:
        url = f"{self._host}/api/chat"
        body = json.dumps(self._payload(b64_image, prompt)).encode("utf-8")
        req = urllib.request.Request(
            url, data=body, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.loads(r.read().decode("utf-8"))
        return data.get("message", {}).get("content", "")