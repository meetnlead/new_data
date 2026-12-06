"""LLM clients. All return the raw text of the assistant reply."""

from __future__ import annotations

from ..context import LLMSettings
from .base import LLMClient, LLMError, parse_json


def get_llm(settings: LLMSettings) -> LLMClient:
    provider = settings.provider.lower()
    if provider == "ollama":
        from .ollama import OllamaClient

        return OllamaClient(settings)
    if provider in ("openai_compat", "openai"):
        from .openai_compat import OpenAICompatClient

        return OpenAICompatClient(settings)
    if provider == "fake":
        from .fake import FakeLLM

        return FakeLLM()
    raise ValueError(f"unknown LLM provider: {settings.provider!r} (use ollama, openai_compat or fake)")


__all__ = ["LLMClient", "LLMError", "get_llm", "parse_json"]
