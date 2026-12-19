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
def load_references(use_file: bool) -> dict:
    """{quien: (wav path, transcript or None)}: historias/umbral/voces/referencias.yaml, else the English Bark takes."""
    refs = {k: (v, None) for k, v in REFERENCES.items()}
    path = STORY / "voces" / "referencias.yaml"
    if use_file and path.exists():
        import yaml

        for who, item in (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).items():
            wav = ROOT / item["wav"]
            if wav.exists():
                refs[who] = (wav, item.get("texto"))
    return refs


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
    ap.add_argument("--refs-ingles", action="store_true", help="ignore voces/referencias.yaml (English Bark takes)")
    args = ap.parse_args(argv)
    from voxcpm import VoxCPM

    started = time.time()
    model = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False)
    sr = model.tts_model.sample_rate
    refs = load_references(not args.refs_ingles)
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
            t0 = time.time()
            ref, ref_text = refs[line["quien"]]
            if ref_text and not args.refs_ingles and line["quien"] != "estacion":
                # Same-language reference with its transcript: VoxCPM's highest-fidelity cloning. The style hint
                # is left out here: in continuation mode it could be read aloud.
                wav = model.generate(text=line["texto"], prompt_wav_path=str(ref), prompt_text=ref_text,
                                     reference_wav_path=str(ref))
            else:
                text = f"({hint}){line['texto']}" if hint else line["texto"]
                wav = model.generate(text=text, reference_wav_path=str(ref))
            audio = np.asarray(wav, dtype="float32").squeeze()
            took = time.time() - t0
            path = folder / f"{k}_{line['quien']}.wav"
            sf.write(path, to_48k(audio, sr), 48000, subtype="PCM_24")
            meta["lineas"].append({"quien": line["quien"], "texto": line["texto"], "archivo": path.name,
                                   "dur_s": round(len(audio) / sr, 2), "segundos_cpu": round(took, 1),
                                   "referencia": str(ref.relative_to(ROOT)), "con_transcripcion": bool(ref_text)})
            print(f"  {n}.{k} {line['quien']:8s} {len(audio) / sr:4.1f} s en {took:4.0f} s", flush=True)
        (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
