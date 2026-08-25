"""Gemini Flash vision provider — cloud-based, user's own free API key.

Calls Google's Generative Language API. No external Python deps required —
uses urllib (or requests if available).

Setup for the user:
  1. https://aistudio.google.com  → sign in with Google
  2. Get API key  → paste into app Settings
"""

from __future__ import annotations

import base64
import imghdr
import json
import logging
import urllib.request
import urllib.error
from typing import Optional

from ai.base_provider import BaseAIProvider

logger = logging.getLogger(__name__)

try:
    import requests  # type: ignore

    _HAS_REQUESTS = True
except ImportError:  # pragma: no cover
    _HAS_REQUESTS = False

_DEFAULT_MODEL = "gemini-3.6-flash"


def _api_url(model: str) -> str:
    return (
        f"https://generativelanguage.googleapis.com/v1/models/"
        f"{model}:generateContent"
    )


class GeminiProvider(BaseAIProvider):
    """Talks to Google Gemini using the user's API key."""

    def __init__(self, api_key: str, model: Optional[str] = None) -> None:
        self._api_key = api_key
        self._model = (model or _DEFAULT_MODEL).strip()

    def is_available(self) -> bool:
        return bool(self._api_key)

    @staticmethod
    def _detect_mime(image_bytes: bytes) -> str:
        kind = imghdr.what(None, image_bytes)
        mapping = {
            "jpeg": "image/jpeg",
            "jpg": "image/jpeg",
            "png": "image/png",
            "gif": "image/gif",
            "webp": "image/webp",
            "bmp": "image/bmp",
        }
        return mapping.get(kind, "image/jpeg")

    def describe_image(self, image_bytes: bytes, prompt: str) -> str:
        if not self.is_available():
            raise RuntimeError("Gemini API key not configured")
        mime = self._detect_mime(image_bytes)
        b64 = base64.b64encode(image_bytes).decode("ascii")
        if _HAS_REQUESTS:
            return self._with_requests(b64, mime, prompt)
        return self._with_urllib(b64, mime, prompt)

    # ------------------------------------------------------------------ #
    def _payload(self, b64_image: str, mime_type: str, prompt: str) -> dict:
        return {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {
                            "mime_type": mime_type,
                            "data": b64_image,
                        }},
                    ]
                }
            ],
            "generationConfig": {"temperature": 0.1},
        }

    def _with_requests(self, b64_image: str, mime_type: str, prompt: str) -> str:
        url = _api_url(self._model)
        resp = requests.post(
            url,
            json=self._payload(b64_image, mime_type, prompt),
            headers={"x-goog-api-key": self._api_key, "Content-Type": "application/json"},
            timeout=120,
        )
        try:
            resp.raise_for_status()
        except requests.HTTPError as exc:
            detail = ""
            try:
                detail = resp.json().get("error", {}).get("message", "")
            except Exception:
                pass
            raise RuntimeError(f"Gemini HTTP {resp.status_code}: {detail or exc}")
        data = resp.json()
        logger.debug("Gemini response: %s", data)
        return self._extract_text(data)

    def _with_urllib(self, b64_image: str, mime_type: str, prompt: str) -> str:
        url = _api_url(self._model)
        body = json.dumps(self._payload(b64_image, mime_type, prompt)).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self._api_key,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = json.loads(exc.read().decode("utf-8")).get("error", {}).get("message", "")
            except Exception:
                pass
            raise RuntimeError(f"Gemini HTTP {exc.code}: {detail or exc.reason}")
        logger.debug("Gemini response: %s", data)
        return self._extract_text(data)

    @staticmethod
    def _extract_text(data: dict) -> str:
        """Pull the text out of Gemini's response JSON, surfacing block reasons."""
        candidates = data.get("candidates")
        if not candidates:
            prompt_feedback = data.get("promptFeedback", {})
            block = prompt_feedback.get("blockReason", "UNKNOWN")
            raise RuntimeError(f"Gemini returned no candidates (blocked: {block})")
        candidate = candidates[0]
        finish = candidate.get("finishReason")
        if finish and finish not in ("STOP", "MAX_TOKENS"):
            raise RuntimeError(f"Gemini finish reason: {finish}")
        try:
            parts = candidate["content"]["parts"]
            return "".join(p.get("text", "") for p in parts)
        except (KeyError, IndexError) as exc:
            logger.error("Gemini response shape unexpected: %s", exc)
            return ""
