"""Orpheus TTS (Canopy Labs) - EXPERIMENTAL.

Expressive LLM-based TTS with inline emotion tags (<sigh>, <laugh>, <gasp>...). Uses the
`orpheus-speech` package, which runs on vLLM. Notes:
  * The model is a Llama-3.2-3B fine-tune: check the license on its Hugging Face page and accept
    it there; set HF_TOKEN in the environment.
  * T4 GPUs lack bfloat16; vLLM needs dtype="half". If it fails, test Orpheus on a newer GPU.

options:
  model: str   default "canopylabs/orpheus-tts-0.1-finetune-prod"
  voice: str   zoe | zac | jess | leo | mia | julia | leah (overrides character.voice)
  dtype: str   torch dtype name, e.g. "half" on T4 (no bfloat16 support)
"""

from __future__ import annotations

import re

import numpy as np

from .base import Line, TTSBackend

TAG_MAP = {"sighs": "<sigh>", "laughs": "<laugh>", "gasps": "<gasp>", "clears throat": "<cough>", "breath": ""}
EMOTION_TAG = {"sadness": "<sigh>", "grief": "<sniffle>", "melancholy": "<sigh>", "joy": "<chuckle>"}
ORPHEUS_VOICES = {"zoe", "zac", "jess", "leo", "mia", "julia", "leah"}


def orpheus_text(line: Line) -> str:
    text = re.sub(r"\[(sighs|laughs|gasps|clears throat|breath)\]",
                  lambda m: TAG_MAP[m.group(1).lower()], line.text, flags=re.I)
    tag = EMOTION_TAG.get(line.emotion)
    if tag and line.intensity >= 0.7 and line.first_in_paragraph and tag not in text:
        text = f"{tag} {text}"
    return re.sub(r"\s+", " ", text).strip()


class OrpheusBackend(TTSBackend):
    name = "orpheus"
    sample_rate = 24000
    max_chars = 300
    max_sentences = 4

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._model = None

    def load(self) -> None:
        if self._model is not None:
            return
        from orpheus_tts import OrpheusModel  # noqa: PLC0415

        name = self.options.get("model", "canopylabs/orpheus-tts-0.1-finetune-prod")
        kwargs = {"model_name": name}
        if self.options.get("dtype"):
            import torch  # noqa: PLC0415

            kwargs["dtype"] = getattr(torch, str(self.options["dtype"]))
        self._model = OrpheusModel(**kwargs)

    def synthesize(self, line: Line) -> np.ndarray:
        self.load()
        voice = self.options.get("voice") or (self.character.voice if self.character.voice in ORPHEUS_VOICES else "leah")
        chunks = self._model.generate_speech(prompt=orpheus_text(line), voice=voice)
        pcm = b"".join(chunks)  # int16 little-endian mono at 24 kHz
        return (np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0).copy()
