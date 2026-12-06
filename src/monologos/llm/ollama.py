from __future__ import annotations

import time
from typing import Any

import httpx

from ..context import LLMSettings
from .base import LLMError


class OllamaClient:
    """Talks to a local Ollama server (https://ollama.com) through /api/chat."""

    def __init__(self, settings: LLMSettings, retries: int = 3):
        self.settings = settings
        self.retries = retries
        self._http = httpx.Client(base_url=settings.base_url.rstrip("/"), timeout=settings.timeout_s)

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        schema: dict[str, Any] | None = None,
        temperature: float | None = None,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self.settings.model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": self.settings.temperature if temperature is None else temperature,
                "num_ctx": self.settings.num_ctx,
            },
        }
        if schema is not None:
            # Ollama >= 0.5 accepts a JSON schema here (structured outputs).
            payload["format"] = schema
        last: Exception | None = None
        for attempt in range(self.retries):
            try:
                resp = self._http.post("/api/chat", json=payload)
                resp.raise_for_status()
                return resp.json()["message"]["content"]
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                last = exc
                time.sleep(2**attempt)
        raise LLMError(f"Ollama request failed after {self.retries} attempts: {last}")
