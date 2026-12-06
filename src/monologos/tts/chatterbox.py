"""Chatterbox (Resemble AI, MIT): zero-shot voice cloning with an emotion-exaggeration control.

The voice comes from `character.voice_ref` (a 5-15 s clean WAV). A good trick is to generate a
reference with Bark (a preset you like) and clone it here for a stable voice.

options:
  device: str              "cuda" (default if available) | "cpu"
  exaggeration_min: float  exaggeration at intensity 0 (default 0.35)
  exaggeration_max: float  exaggeration at intensity 1 (default 0.95)
  temperature: float       default 0.8
"""

from __future__ import annotations

import numpy as np

from .base import Line, TTSBackend, set_seed, strip_nonverbal, to_mono_float

CALM = {"neutral", "calm", "whisper", "tender", "wistful"}


class ChatterboxBackend(TTSBackend):
    name = "chatterbox"
    max_chars = 300
    max_sentences = 4

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._model = None
        self._ref = None

    def load(self) -> None:
        if self._model is not None:
            return
        import torch  # noqa: PLC0415
        from chatterbox.tts import ChatterboxTTS  # noqa: PLC0415

        device = self.options.get("device") or ("cuda" if torch.cuda.is_available() else "cpu")
        self._model = ChatterboxTTS.from_pretrained(device=device)
        self.sample_rate = int(self._model.sr)
        ref = self.character.voice_ref
        if ref:
            from pathlib import Path  # noqa: PLC0415

            p = Path(ref)
            if not p.is_absolute() and self.base_dir is not None:
                p = Path(self.base_dir) / p
            if not p.exists():
                raise FileNotFoundError(f"voice_ref not found: {p}")
            self._ref = str(p)

    def controls(self, line: Line) -> tuple[float, float]:
        lo = float(self.options.get("exaggeration_min", 0.35))
        hi = float(self.options.get("exaggeration_max", 0.95))
        intensity = line.intensity * (0.6 if line.emotion in CALM else 1.0)
        exaggeration = lo + (hi - lo) * intensity
        # Chatterbox's README: with high exaggeration, lower cfg keeps pacing natural.
        cfg = 0.5 if exaggeration < 0.6 else 0.3
        return round(exaggeration, 3), cfg

    def synthesize(self, line: Line) -> np.ndarray:
        self.load()
        exaggeration, cfg = self.controls(line)
        set_seed(line.seed)
        wav = self._model.generate(strip_nonverbal(line.text), audio_prompt_path=self._ref,
                                   exaggeration=exaggeration, cfg_weight=cfg,
                                   temperature=float(self.options.get("temperature", 0.8)))
        return to_mono_float(wav)
