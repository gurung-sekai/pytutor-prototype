"""Thin wrapper around the Groq chat completions API.

The rest of the application depends only on the ``LLMClient`` protocol
(``complete_json``), so the provider can be swapped, or faked in tests,
without touching the diagnostic engine. The API key is read server-side and
never leaves this module.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """The model could not be reached or returned unusable content."""


class LLMClient(Protocol):
    model: str

    def complete_json(self, system: str, user: str) -> dict[str, Any]:
        """Send a system and user prompt; return the reply parsed as a JSON object."""
        ...


class GroqLLMClient:
    """Groq-hosted GPT-OSS 120B, configured as in PyTutor Mini (temperature 0.2)."""

    def __init__(
        self,
        api_key: str,
        model: str = "openai/gpt-oss-120b",
        temperature: float = 0.2,
        timeout: float = 30.0,
        max_completion_tokens: int = 2048,
    ):
        # Imported lazily so offline mode and tests do not need the SDK.
        from groq import Groq

        if not api_key:
            raise LLMError("GROQ_API_KEY is not set.")
        self.model = model
        self._temperature = temperature
        self._max_tokens = max_completion_tokens
        self._client = Groq(api_key=api_key, timeout=timeout, max_retries=1)

    def complete_json(self, system: str, user: str) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            response = self._client.chat.completions.create(
                model=self.model,
                temperature=self._temperature,
                max_completion_tokens=self._max_tokens,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            )
        except Exception as exc:  # the SDK raises several distinct error types
            raise LLMError(f"Groq request failed: {type(exc).__name__}: {exc}") from exc

        content = (response.choices[0].message.content or "").strip()
        logger.debug("Groq call took %.2fs", time.perf_counter() - started)
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise LLMError("Model reply was not valid JSON.") from exc
        if not isinstance(data, dict):
            raise LLMError("Model reply was JSON but not an object.")
        return data
