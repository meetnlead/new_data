from __future__ import annotations

import numpy as np

from .base import SLOW_EMOTIONS, Line, TTSBackend, strip_nonverbal


class DummyBackend(TTSBackend):
    """No model: produces a soft tone (or silence) as long as the text would take to say.

    Useful to check timing, pauses and the DAW import without a GPU.
    options: wpm (default 140), tone (default True), tone_hz (default 220)
    """

    name = "dummy"
    sample_rate = 24000

    def synthesize(self, line: Line) -> np.ndarray:
        wpm = float(self.options.get("wpm", 140))
        if line.emotion in SLOW_EMOTIONS:
            wpm *= 0.9
        words = max(1, len(strip_nonverbal(line.text).split()))
        n = int(self.sample_rate * words / wpm * 60)
        if not self.options.get("tone", True):
            return np.zeros(n, dtype=np.float32)
        t = np.arange(n, dtype=np.float32) / self.sample_rate
        hz = float(self.options.get("tone_hz", 220))
        env = 0.5 * (1 + np.sin(2 * np.pi * 3.0 * t))  # syllable-like amplitude wobble
        return (0.1 * (0.3 + line.intensity) * env * np.sin(2 * np.pi * hz * t)).astype(np.float32)
