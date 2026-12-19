"""Misión Umbral in Spanish with VoxCPM2: one dry take per line, voices cloned from the English Bark takes, with a
style hint from the clip's emotion. Runs in its own venv (/opt/voxcpm/venv); montar.py does the radio and the WER.

    /opt/voxcpm/venv/bin/python tools/umbral/motor_voxcpm.py 52 70 91 [--out out/umbral_es/voxcpm]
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
REFERENCES = {
    "victor": ROOT / "out/umbral/019/1_victor.wav",
    "central": ROOT / "out/umbral/052/2_central.wav",
    "estacion": ROOT / "out/umbral/070/2_estacion.wav",
}
STYLE = [(("urgent", "tension", "fear", "pressure", "shock", "anger", "frustrat"), "tenso, contenido, por radio"),
         (("wonder", "awe", "tender", "memory", "nostalg", "calm", "quiet", "peace"), "calmo, íntimo, en voz baja"),
         (("temptation", "doubt", "tired"), "cansado, pensativo")]


def style(emotion: str | None) -> str:
    e = (emotion or "").lower()
    for keys, hint in STYLE:
        if any(k in e for k in keys):
            return hint
    return "natural, sereno"


def to_48k(audio: np.ndarray, sr: int) -> np.ndarray:
    if sr == 48000:
        return audio.astype("float32")
    t = np.arange(0, len(audio), sr / 48000)
    return np.interp(t, np.arange(len(audio)), audio).astype("float32")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("clips", type=int, nargs="+")
    ap.add_argument("--out", type=Path, default=ROOT / "out/umbral_es/voxcpm")
    ap.add_argument("--sin-estilo", action="store_true")
    args = ap.parse_args(argv)
    from voxcpm import VoxCPM

    started = time.time()
    model = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False)
    sr = model.tts_model.sample_rate
    print(f"voxcpm listo en {time.time() - started:.0f} s (sr {sr})", flush=True)
    rows = {json.loads(l)["clip"]: json.loads(l)
            for l in (STORY / "clips_es.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()}
    for n in args.clips:
        clip = rows[n]
        folder = args.out / f"{n:03d}"
        folder.mkdir(parents=True, exist_ok=True)
        hint = None if args.sin_estilo else style(clip.get("emocion"))
        meta = {"motor": "voxcpm2", "clip": n, "fase": clip.get("fase"), "estilo": hint, "lineas": []}
        for k, line in enumerate(clip["lineas"], 1):
            text = f"({hint}){line['texto']}" if hint else line["texto"]
            t0 = time.time()
            wav = model.generate(text=text, reference_wav_path=str(REFERENCES[line["quien"]]))
            audio = np.asarray(wav, dtype="float32").squeeze()
            took = time.time() - t0
            path = folder / f"{k}_{line['quien']}.wav"
            sf.write(path, to_48k(audio, sr), 48000, subtype="PCM_24")
            meta["lineas"].append({"quien": line["quien"], "texto": line["texto"], "archivo": path.name,
                                   "dur_s": round(len(audio) / sr, 2), "segundos_cpu": round(took, 1)})
            print(f"  {n}.{k} {line['quien']:8s} {len(audio) / sr:4.1f} s en {took:4.0f} s", flush=True)
        (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
