"""Kokoro (82M, Apache-2.0): fast even on CPU, consistent, but not very expressive.

Meant for quick local previews of a script's timing on a machine without a usable GPU.

options:
  voice: str      Kokoro voice id, e.g. af_heart, am_michael, bm_george (default af_heart)
  lang_code: str  "a" American English, "b" British English, "e" Spanish... (default "a")
"""

from __future__ import annotations

import numpy as np

from .base import FAST_EMOTIONS, SLOW_EMOTIONS, Line, TTSBackend, strip_nonverbal, to_mono_float


class KokoroBackend(TTSBackend):
    name = "kokoro"
    sample_rate = 24000
    max_chars = 400
    max_sentences = 5

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pipe = None

    def load(self) -> None:
        if self._pipe is None:
            from kokoro import KPipeline  # noqa: PLC0415

            self._pipe = KPipeline(lang_code=self.options.get("lang_code", "a"))

    def synthesize(self, line: Line) -> np.ndarray:
        self.load()
        speed = 1.0
        if line.emotion in SLOW_EMOTIONS:
            speed = 0.9
        elif line.emotion in FAST_EMOTIONS:
            speed = 1.0 + 0.1 * line.intensity
        voice = self.options.get("voice", "af_heart")
        parts = [to_mono_float(audio) for _, _, audio in self._pipe(strip_nonverbal(line.text), voice=voice, speed=speed)]
        return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)
