from __future__ import annotations

import os
import time
from typing import Any

import httpx

from ..context import LLMSettings
from .base import LLMError


class OpenAICompatClient:
    """Any OpenAI-compatible chat endpoint (Groq, Gemini's OpenAI endpoint, LM Studio, vLLM...).

    `base_url` must include the version prefix, e.g. https://api.groq.com/openai/v1
    The API key is read from the environment variable named in `api_key_env`.
    """

    def __init__(self, settings: LLMSettings, retries: int = 4):
        self.settings = settings
        self.retries = retries
        headers = {}
        if settings.api_key_env:
            key = os.environ.get(settings.api_key_env)
            if not key:
                raise LLMError(f"environment variable {settings.api_key_env} is not set")
            headers["Authorization"] = f"Bearer {key}"
        self._http = httpx.Client(base_url=settings.base_url.rstrip("/"), timeout=settings.timeout_s, headers=headers)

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
            "temperature": self.settings.temperature if temperature is None else temperature,
        }
        if schema is not None:
            # json_object is the most widely supported mode; the schema itself is in the prompt.
            payload["response_format"] = {"type": "json_object"}
        last: Exception | None = None
        for attempt in range(self.retries):
            try:
                resp = self._http.post("/chat/completions", json=payload)
                if resp.status_code == 429:  # free tiers rate-limit: back off and retry
                    time.sleep(5 * (attempt + 1))
                    continue
                resp.raise_for_status()
                return resp.json()["choices"][0]["message"]["content"]
            except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
                last = exc
                time.sleep(2**attempt)
        raise LLMError(f"chat request failed after {self.retries} attempts: {last}")
