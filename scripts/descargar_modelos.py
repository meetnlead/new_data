"""Download every model the production server uses, once, into the usual caches.

    python scripts/descargar_modelos.py [--sin-bark] [--sin-whisper]

- Bark: the large text model + the small coarse and fine models (the mix chosen by ear; src/monologos/tts/bark.py
  loads the same), plus the EnCodec codec and the BERT tokenizer Bark uses. Cache: $XDG_CACHE_HOME/suno (~/.cache).
- Whisper (faster-whisper): base.en, for the worker's per-take QA, and small.en, for tools/clip_qa.py. Cache: $HF_HOME.
"""
from __future__ import annotations

import argparse
import os
import sys
import time


def bark_models() -> None:
    # torch>=2.6 loads with weights_only=True by default, which rejects Bark's checkpoints (same as tts/bark.py).
    os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")
    from bark.generation import preload_models

    preload_models(text_use_gpu=False, text_use_small=False, coarse_use_gpu=False, coarse_use_small=True,
                   fine_use_gpu=False, fine_use_small=True, codec_use_gpu=False)


def whisper_models(names: tuple[str, ...] = ("base.en", "small.en")) -> None:
    from faster_whisper import WhisperModel

    for name in names:
        WhisperModel(name, device="cpu", compute_type="int8")
        print(f"whisper {name}: listo")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sin-bark", action="store_true")
    ap.add_argument("--sin-whisper", action="store_true")
    args = ap.parse_args(argv)
    started = time.time()
    if not args.sin_bark:
        print("bark: descargando (texto grande + coarse/fine chicos + encodec)…", flush=True)
        bark_models()
        print("bark: listo")
    if not args.sin_whisper:
        whisper_models()
    print(f"modelos listos en {time.time() - started:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
