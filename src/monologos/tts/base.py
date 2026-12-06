"""Engine-neutral TTS interface.

The script carries an `emotion` + `intensity` per paragraph; each backend translates them into
its own controls (Bark: text cues and sampling temperature; Chatterbox: exaggeration/cfg;
Orpheus: emotion tags; Kokoro: speed only).
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np

from ..context import Character

# Emotions that usually sound better slower / hushed, or faster / brighter.
SLOW_EMOTIONS = {"melancholy", "wistful", "sadness", "grief", "dread", "whisper", "tender", "calm"}
FAST_EMOTIONS = {"excitement", "joy", "anxiety", "fear", "anger"}

NONVERBAL_RE = re.compile(r"\[(sighs|laughs|gasps|breath|clears throat)\]", re.I)


@dataclass
class Line:
    """One chunk of text to voice (a few sentences of a paragraph)."""

    text: str
    emotion: str = "neutral"
    intensity: float = 0.5
    seed: int = 0
    first_in_paragraph: bool = True


class TTSBackend(ABC):
    name: str = "base"
    sample_rate: int = 24000
    # Chunking hints for the renderer (Bark is unstable above ~13 s / ~220 characters).
    max_chars: int = 220
    max_sentences: int = 3

    def __init__(self, character: Character, options: dict | None = None, base_dir=None):
        self.character = character
        self.options = dict(options or {})
        self.base_dir = base_dir

    def load(self) -> None:
        """Load models (called once, lazily, before the first synthesis)."""

    @abstractmethod
    def synthesize(self, line: Line) -> np.ndarray:
        """Return mono float32 audio in [-1, 1] at `self.sample_rate`."""

    def cache_key(self) -> str:
        """Anything that changes the produced audio for the same text."""
        opts = ",".join(f"{k}={self.options[k]}" for k in sorted(self.options))
        return f"{self.name}|{self.character.voice}|{self.character.voice_ref}|{opts}"


def strip_nonverbal(text: str) -> str:
    return re.sub(r"\s+", " ", NONVERBAL_RE.sub(" ", text)).strip()


def set_seed(seed: int) -> None:
    import random

    random.seed(seed)
    np.random.seed(seed % (2**32))
    try:
        import torch

        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
    except ImportError:
        pass


def to_mono_float(audio) -> np.ndarray:
    if hasattr(audio, "detach"):  # torch tensor
        audio = audio.detach().float().cpu().numpy()
    a = np.asarray(audio, dtype=np.float32)
    if a.ndim > 1:
        a = a.reshape(-1) if 1 in a.shape else a.mean(axis=0 if a.shape[0] < a.shape[-1] else -1)
    return np.clip(a, -1.0, 1.0)
