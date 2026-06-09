"""
GeminiCliLLMAdapter — wraps the existing GeminiCliProvider.

Does NOT duplicate subprocess logic. Delegates entirely to
modules.gemini_cli_provider.GeminiCliProvider.generate_content().
"""

from __future__ import annotations
import logging
from typing import Dict, Any

from ...domain.ports.llm_port import LLMPort, LLMError

logger = logging.getLogger(__name__)


class GeminiCliLLMAdapter(LLMPort):
    """
    LLMPort implementation backed by GeminiCliProvider (Gemini CLI subprocess).

    Args:
        config: full app_config dict (provider resolves model internally)
        model_override: optional model name override (e.g. "gemini-2.5-flash")
    """

    def __init__(self, config: Dict[str, Any], model_override: str | None = None):
        # Lazy import to avoid circular deps and allow mocking in tests
        from modules.gemini_cli_provider import GeminiCliProvider
        cfg = dict(config)
        if model_override:
            # Inject model into a path the provider checks
            cfg.setdefault("gemini_cli", {})["model"] = model_override
        self._provider = GeminiCliProvider(cfg)

    def generate(self, prompt: str, timeout_sec: int = 60) -> str:
        """
        Call Gemini CLI and return raw text response.
        GeminiCliProvider already handles retry (3 attempts) and rate limiting.

        Raises:
            LLMError on unrecoverable failure.
        """
        try:
            result = self._provider.generate_content(prompt)
            if not result or not result.strip():
                raise LLMError("GeminiCliProvider returned empty response")
            return result.strip()
        except LLMError:
            raise
        except Exception as exc:
            raise LLMError(f"GeminiCliProvider failed: {exc}") from exc
