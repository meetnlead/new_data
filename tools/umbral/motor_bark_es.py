"""Misión Umbral in Spanish with Bark (int8), at a chosen text temperature: one dry take per line, babble included.

    PYTHONPATH=src /opt/monologos/venv/bin/python tools/umbral/motor_bark_es.py 52 70 91 --temp 0.95

Writes <out>/<nnn>/<k>_<quien>.wav (dry, 48 kHz) and meta.json, the same format as motor_chatterbox.py, so montar.py
builds the radio version and the Spanish WER.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import soundfile as sf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "src"))
sys.path.insert(0, str(HERE.parent))

from comun import ROOT, STORY, load_config, read_jsonl  # noqa: E402
from radio import SR, to_48k  # noqa: E402

# Spanish Bark voices: Víctor's (approved in the voice test) and one per choir, the most distinct by pitch.
VOICES = {"victor": "v2/es_speaker_2", "central": "v2/es_speaker_9", "estacion": "v2/es_speaker_4"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("clips", type=int, nargs="+")
    ap.add_argument("--temp", type=float, default=0.95)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    out = args.out or ROOT / f"out/umbral_es/bark_{args.temp:.2f}"
    cfg = load_config(STORY)
    cfg = {**cfg, "whisper": {"modelo": "small", "idioma": "es"}, "pista_whisper": "Víctor, Central, Estación."}
    import escena

    voices = escena.Voices(cfg)
    clips = {c["clip"]: c for c in read_jsonl(STORY / "clips_es.jsonl")}
    for n in args.clips:
        clip = clips[n]
        folder = out / f"{n:03d}"
        folder.mkdir(parents=True, exist_ok=True)
        meta = {"motor": f"bark-es {args.temp}", "clip": n, "fase": clip.get("fase"), "lineas": []}
        for k, line in enumerate(clip["lineas"], 1):
            t0 = time.time()
            audio = voices.take(line["texto"], VOICES[line["quien"]], args.temp, int(cfg["semilla"]) * 31 + n * 7 + k)
            took = time.time() - t0
            path = folder / f"{k}_{line['quien']}.wav"
            sf.write(path, to_48k(audio, 24000), SR, subtype="PCM_24")
            meta["lineas"].append({"quien": line["quien"], "texto": line["texto"], "archivo": path.name,
                                   "voz": VOICES[line["quien"]], "text_temp": args.temp,
                                   "dur_s": round(len(audio) / 24000, 2), "segundos_cpu": round(took, 1)})
            print(f"  {n}.{k} {line['quien']:8s} {len(audio) / 24000:4.1f} s en {took:4.0f} s", flush=True)
        (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
