"""Misión Umbral in Spanish with Chatterbox Multilingual: one dry take per spoken line, voices cloned from the English
Bark takes the user liked. Runs in its own venv (/opt/chatterbox/venv), so it only uses the standard library, numpy,
soundfile and chatterbox; the radio treatment and the Spanish Whisper check are done afterwards by montar.py.

    /opt/chatterbox/venv/bin/python tools/umbral/motor_chatterbox.py 52 70 91 [--out out/umbral_es/chatterbox]
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
STORY = ROOT / "historias" / "umbral"
# Reference voices: clean English Bark takes (WER 0) of each character.
REFERENCES = {
    "victor": ROOT / "out/umbral/019/1_victor.wav",     # en_speaker_6, "I was maybe eight..."
    "central": ROOT / "out/umbral/052/2_central.wav",   # en_speaker_8, "Release the cargo..."
    "estacion": ROOT / "out/umbral/070/2_estacion.wav",  # en_speaker_7, "We are with you..."
}
CALM = ("calm", "peace", "tender", "memory", "quiet", "nostalg", "wonder", "content")
TENSE = ("urgent", "tension", "fear", "anger", "pressure", "shock", "frustrat", "temptation")


def exaggeration(emotion: str | None) -> float:
    e = (emotion or "").lower()
    if any(k in e for k in TENSE):
        return 0.65
    if any(k in e for k in CALM):
        return 0.4
    return 0.5


def to_48k(audio: np.ndarray, sr: int) -> np.ndarray:
    if sr == 48000:
        return audio.astype("float32")
    t = np.arange(0, len(audio), sr / 48000)
    return np.interp(t, np.arange(len(audio)), audio).astype("float32")


def read_clips(numbers: list[int]) -> list[dict]:
    rows = [json.loads(l) for l in (STORY / "clips_es.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    by = {r["clip"]: r for r in rows}
    return [by[n] for n in numbers]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("clips", type=int, nargs="+")
    ap.add_argument("--out", type=Path, default=ROOT / "out/umbral_es/chatterbox")
    ap.add_argument("--cfg", type=float, default=0.0, help="cfg_weight; 0 avoids carrying the English accent over")
    args = ap.parse_args(argv)

    import torch
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS

    torch.set_num_threads(max(1, (__import__("os").cpu_count() or 4)))
    started = time.time()
    model = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
    print(f"chatterbox listo en {time.time() - started:.0f} s", flush=True)
    for clip in read_clips(args.clips):
        folder = args.out / f"{clip['clip']:03d}"
        folder.mkdir(parents=True, exist_ok=True)
        meta = {"motor": "chatterbox-multilingual", "clip": clip["clip"], "fase": clip.get("fase"), "lineas": []}
        ex = exaggeration(clip.get("emocion"))
        for k, line in enumerate(clip["lineas"], 1):
            t0 = time.time()
            wav = model.generate(line["texto"], language_id="es", audio_prompt_path=str(REFERENCES[line["quien"]]),
                                 exaggeration=ex, cfg_weight=args.cfg)
            audio = wav.squeeze().cpu().numpy()
            took = time.time() - t0
            path = folder / f"{k}_{line['quien']}.wav"
            sf.write(path, to_48k(audio, model.sr), 48000, subtype="PCM_24")
            meta["lineas"].append({"quien": line["quien"], "texto": line["texto"], "archivo": path.name,
                                   "dur_s": round(len(audio) / model.sr, 2), "segundos_cpu": round(took, 1),
                                   "exaggeration": ex, "cfg_weight": args.cfg})
            print(f"  {clip['clip']}.{k} {line['quien']:8s} {len(audio) / model.sr:4.1f} s en {took:4.0f} s", flush=True)
        (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
