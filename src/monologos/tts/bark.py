"""Bark (suno-ai/bark, MIT): expressive but unpredictable text-to-audio.

options:
  small_models: bool   use the small checkpoints (~8 GB VRAM instead of ~12 GB). Default False.
  offload_cpu: bool    keep idle sub-models on CPU to save VRAM. Default False.
  text_temp: float     base semantic temperature (prosody variety). Default 0.7.
  waveform_temp: float Default 0.7.
  continuity: str      "preset" (every chunk starts from the voice preset; most stable) or
                       "chain" (chunks of the same paragraph continue from the previous one).
  emotion_cues: bool   rewrite punctuation according to the emotion. Default True.
"""

from __future__ import annotations

import os
import re

import numpy as np

from .base import FAST_EMOTIONS, Line, TTSBackend, set_seed, to_mono_float

HESITANT = {"fear", "dread", "anxiety", "confusion", "grief"}
LOUD = {"anger", "excitement", "joy"}


def bark_text(line: Line, nonverbal: bool = True, emotion_cues: bool = True) -> str:
    text = line.text
    # Neutral tags -> Bark syntax. [breath] has no Bark token: a pause reads better.
    text = re.sub(r"\[breath\]", "...", text, flags=re.I)
    if not nonverbal:
        text = re.sub(r"\[(sighs|laughs|gasps|clears throat)\]", " ", text, flags=re.I)
    if emotion_cues:
        e, i = line.emotion, line.intensity
        if e == "whisper":
            text = text.lower().rstrip(".!") + "..."
        elif e in HESITANT and i >= 0.6:
            text = text.replace(", ", "... ", 1)
        elif e in LOUD and i >= 0.75:
            text = re.sub(r"\.(\s|$)", r"!\1", text, count=2)
    return re.sub(r"\s+", " ", text).strip()


class BarkBackend(TTSBackend):
    name = "bark"
    sample_rate = 24000
    max_chars = 220
    max_sentences = 3

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._loaded = False
        self._prev_full = None

    def load(self) -> None:
        if self._loaded:
            return
        small = bool(self.options.get("small_models", False))
        os.environ.setdefault("SUNO_USE_SMALL_MODELS", "1" if small else "")
        if self.options.get("offload_cpu"):
            os.environ["SUNO_OFFLOAD_CPU"] = "True"
        # torch>=2.6 defaults torch.load(weights_only=True), which rejects Bark's checkpoints.
        os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")
        from bark import preload_models  # noqa: PLC0415  (heavy import, only when used)

        preload_models(text_use_small=small, coarse_use_small=small, fine_use_small=small)
        self._loaded = True

    def synthesize(self, line: Line) -> np.ndarray:
        self.load()
        from bark import generate_audio  # noqa: PLC0415

        base_t = float(self.options.get("text_temp", 0.7))
        text_temp = min(0.9, max(0.5, base_t + 0.15 * (line.intensity - 0.5)
                                 + (0.05 if line.emotion in FAST_EMOTIONS else 0.0)))
        waveform_temp = float(self.options.get("waveform_temp", 0.7))
        history = self.character.voice
        if self.options.get("continuity", "preset") == "chain" and not line.first_in_paragraph and self._prev_full:
            history = self._prev_full
        set_seed(line.seed)
        text = bark_text(line, nonverbal=True, emotion_cues=self.options.get("emotion_cues", True))
        full, audio = generate_audio(text, history_prompt=history, text_temp=text_temp,
                                     waveform_temp=waveform_temp, silent=True, output_full=True)
        self._prev_full = full
        return to_mono_float(audio)
