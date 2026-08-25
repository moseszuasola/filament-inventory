"""Abstract AI provider interface (Strategy Pattern).

Any vision-capable AI backend implements this. The rest of the app only
talks to BaseAIProvider, so swapping Ollama for Claude/OpenAI is a one-line
change in config.py + a new concrete class here.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class BaseAIProvider(ABC):
    """Contract for a vision-capable AI provider."""

    @abstractmethod
    def describe_image(self, image_bytes: bytes, prompt: str) -> str:
        """Send an image + prompt to the model and return raw text output."""
        ...

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if the provider is correctly configured and reachable."""
        ...