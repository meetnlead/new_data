"""Bark (suno-ai/bark, MIT): expressive but unpredictable text-to-audio.

The defaults reproduce the configuration chosen by ear on a Kaggle T4 (quick test, iteration 2):
full text->semantic model (it carries the prosody: pauses, tone), small coarse and fine models
(acoustic detail only), fixed temperatures 0.7 / 0.7 / 0.5, at most 2 sentences per chunk and a
duration cap per chunk. RTF ~2.5 on a T4 with 3.5 GB of VRAM, against ~4.7 and 5 GB for full Bark.
The batched fp16 `transformers` port was ~5x faster but flattened pauses and intonation.

options:
  models: str          "mixed" (default: full text model, small coarse/fine), "full" or "small".
  small_models: bool   legacy alias for models="small".
  offload_cpu: bool    keep idle sub-models on CPU to save VRAM. Default False.
  text_temp: float     semantic temperature (prosody variety). Default 0.7.
  coarse_temp: float   Default 0.7 (waveform_temp is accepted as an alias).
  fine_temp: float     Default 0.5.
  emotion_temp: bool   nudge text_temp with the paragraph's emotion and intensity. Default False:
                       the fixed 0.7 sounded calmer and more natural.
  max_duration: bool   cap each chunk at ~1.6x its expected spoken length, so a runaway
                       generation stops early instead of producing seconds of babble. Default True.
  continuity: str      "preset" (every chunk starts from the voice preset; most stable) or
                       "chain" (chunks of the same paragraph continue from the previous one).
  emotion_cues: bool   rewrite punctuation according to the emotion. Default False (the approved
                       samples used the script's own punctuation).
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
    max_chars = 200
    max_sentences = 2

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._loaded = False
        self._prev_full = None
        # Full Bark history of recent takes, by seed: a kept take can be saved and reused as a voice.
        self.histories: dict[int, dict] = {}

    def _models(self) -> tuple[bool, bool, bool]:
        """(text_small, coarse_small, fine_small)."""
        models = str(self.options.get("models", "small" if self.options.get("small_models") else "mixed"))
        if models not in {"mixed", "full", "small"}:
            raise ValueError(f"bark: models must be mixed, full or small, not {models!r}")
        return models == "small", models != "full", models != "full"

    def load(self) -> None:
        if self._loaded:
            return
        if self.options.get("offload_cpu"):
            os.environ["SUNO_OFFLOAD_CPU"] = "True"
        # torch>=2.6 defaults torch.load(weights_only=True), which rejects Bark's checkpoints.
        os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")
        from bark.generation import preload_models  # noqa: PLC0415  (heavy import, only when used)

        text_small, coarse_small, fine_small = self._models()
        preload_models(text_use_small=text_small, coarse_use_small=coarse_small, fine_use_small=fine_small)
        self._loaded = True

    def temperatures(self, line: Line) -> tuple[float, float, float]:
        text_temp = float(self.options.get("text_temp", 0.7))
        if self.options.get("emotion_temp", False):
            text_temp = min(0.9, max(0.5, text_temp + 0.15 * (line.intensity - 0.5)
                                     + (0.05 if line.emotion in FAST_EMOTIONS else 0.0)))
        coarse_temp = float(self.options.get("coarse_temp", self.options.get("waveform_temp", 0.7)))
        return text_temp, coarse_temp, float(self.options.get("fine_temp", 0.5))

    def synthesize(self, line: Line) -> np.ndarray:
        self.load()
        from bark.generation import (  # noqa: PLC0415
            codec_decode, generate_coarse, generate_fine, generate_text_semantic)

        text_temp, coarse_temp, fine_temp = self.temperatures(line)
        history = self.character.voice
        if self.options.get("continuity", "preset") == "chain" and not line.first_in_paragraph and self._prev_full:
            history = self._prev_full
        set_seed(line.seed)
        text = bark_text(line, nonverbal=True, emotion_cues=self.options.get("emotion_cues", False))
        cap = max_duration_s(text) if self.options.get("max_duration", True) else None
        semantic = generate_text_semantic(text, history_prompt=history, temp=text_temp, silent=True,
                                          use_kv_caching=True, max_gen_duration_s=cap)
        coarse = generate_coarse(semantic, history_prompt=history, temp=coarse_temp, silent=True,
                                 use_kv_caching=True)
        fine = generate_fine(coarse, history_prompt=history, temp=fine_temp, silent=True)
        self._prev_full = {"semantic_prompt": semantic, "coarse_prompt": coarse, "fine_prompt": fine}
        self.histories[line.seed] = self._prev_full
        while len(self.histories) > 16:
            self.histories.pop(next(iter(self.histories)))
        return to_mono_float(codec_decode(fine))


def max_duration_s(text: str, words_per_second: float = 2.2, margin: float = 1.6) -> float:
    """Generous upper bound for the spoken length of `text`; pauses ("...") get extra time."""
    words = len(re.findall(r"[\w']+", text))
    return words / words_per_second * margin + 1.5 + 0.5 * text.count("...")
