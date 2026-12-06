"""TTS backends behind one interface. Heavy libraries are imported only when a backend loads."""

from __future__ import annotations

from ..context import Context
from .base import Line, TTSBackend

BACKENDS = {
    "dummy": ("monologos.tts.dummy", "DummyBackend"),
    "bark": ("monologos.tts.bark", "BarkBackend"),
    "chatterbox": ("monologos.tts.chatterbox", "ChatterboxBackend"),
    "orpheus": ("monologos.tts.orpheus", "OrpheusBackend"),
    "kokoro": ("monologos.tts.kokoro", "KokoroBackend"),
}


def get_backend(ctx: Context, name: str | None = None, options: dict | None = None) -> TTSBackend:
    import importlib

    name = (name or ctx.tts.backend).lower()
    if name not in BACKENDS:
        raise ValueError(f"unknown TTS backend {name!r}; choose one of {', '.join(BACKENDS)}")
    module, cls = BACKENDS[name]
    opts = dict(ctx.tts.options) if name == ctx.tts.backend else {}
    opts.update(options or {})
    return getattr(importlib.import_module(module), cls)(ctx.character, opts, base_dir=ctx.base_dir)


__all__ = ["BACKENDS", "Line", "TTSBackend", "get_backend"]
