"""AI provider factory.

Reads the chosen provider from runtime_settings (settings.json) with a
fallback to config.py. Add a new provider by:
  1. Creating a class in ai/<name>_provider.py that subclasses BaseAIProvider.
  2. Adding an `if` branch here.

The "none" provider is the default — manual entry mode, no AI initialised.
"""

from __future__ import annotations

import logging
from typing import Optional

from ai.base_provider import BaseAIProvider

logger = logging.getLogger(__name__)


def get_provider() -> Optional[BaseAIProvider]:
    import runtime_settings as rs

    name = rs.get("ai_provider", "none").lower().strip()

    # ------------------------------------------------------------------ #
    if name == "none":
        logger.info("AI provider: None (manual entry mode).")
        return None

    # ------------------------------------------------------------------ #
    if name == "gemini":
        key = rs.get("gemini_api_key", "")
        if not key:
            logger.warning("ai_provider=gemini but no API key set; "
                           "returning NoneProvider until key is provided.")
            return None
        from ai.gemini_provider import GeminiProvider

        model = rs.get("gemini_model") or "gemini-3.6-flash"
        logger.info("AI provider: Gemini %s (user API key).", model)
        return GeminiProvider(key, model=model)

    # ------------------------------------------------------------------ #
    if name == "ollama":
        host = rs.get("ollama_host") or "http://localhost:11434"
        model = rs.get("ollama_model") or "minicpm-v"
        from ai.ollama_provider import OllamaProvider

        logger.info("AI provider: Ollama (%s @ %s).", model, host)
        return OllamaProvider(host=host, model=model)

    # ------------------------------------------------------------------ #
    if name == "claude":
        if not rs.get("anthropic_api_key"):
            logger.warning("ai_provider=claude but no key; using NoneProvider.")
            from ai.none_provider import NoneProvider
            return NoneProvider()
        from ai.claude_provider import ClaudeProvider  # type: ignore
        return ClaudeProvider()

    # ------------------------------------------------------------------ #
    if name == "openai":
        if not rs.get("openai_api_key"):
            logger.warning("ai_provider=openai but no key; using NoneProvider.")
            from ai.none_provider import NoneProvider
            return NoneProvider()
        from ai.openai_provider import OpenAIProvider  # type: ignore
        return OpenAIProvider()

    # ------------------------------------------------------------------ #
    logger.warning("Unknown ai_provider '%s'; using NoneProvider (manual).", name)
    from ai.none_provider import NoneProvider
    return NoneProvider()