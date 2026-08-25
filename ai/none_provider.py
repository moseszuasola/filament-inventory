"""No-op AI provider — used when the user picks "None" (manual entry only).

Every method signals "unavailable" so the app gracefully hides AI
features without any errors. This guarantees the manual path works
even when no AI is (or can be) configured.
"""

from __future__ import annotations

from ai.base_provider import BaseAIProvider


class NoneProvider(BaseAIProvider):
    """Sentinel provider — always unavailable, never raises on init."""

    def is_available(self) -> bool:
        return False

    def describe_image(self, image_bytes: bytes, prompt: str) -> str:
        raise RuntimeError("AI is disabled (manual mode). "
                           "Enable an AI provider in Settings.")