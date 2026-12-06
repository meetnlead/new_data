"""Phase 0 benchmark: voice the same emotional paragraphs with one backend and record metrics.

Run one backend per environment (they pin different torch versions), then compare the folders
with `monologos blind` and score them by ear.
"""

from __future__ import annotations

import csv
import json
import platform
import random
import shutil
import time
from pathlib import Path

import numpy as np

from .render import audio as A
from .render.chunker import chunk_paragraph
from .script.models import Paragraph, read_script
from .tts.base import Line, TTSBackend

BENCH_PARAGRAPHS = [
    Paragraph(emotion="melancholy", intensity=0.6, text=(
        "Every night I climb the same one hundred and twelve steps. I used to count them out loud, "
        "the way my father did... now I count them in silence, and the silence counts back.")),
    Paragraph(emotion="fear", intensity=0.8, text=(
        "There. Did you hear it? Three knocks on the iron door, and nobody has rowed out here in weeks. "
        "I am not going to open it. I am not going to open it.")),
    Paragraph(emotion="excitement", intensity=0.85, text=(
        "A light! On the horizon, a real light, blinking back at me! After all this time, someone "
        "is answering. I knew it. I always knew the sea would send someone.")),
    Paragraph(emotion="whisper", intensity=0.5, text=(
        "Come closer. I will tell you where I hid the letter. Not under the floor, they always look under "
        "the floor. It is inside the lamp, where the fire keeps it warm.")),
    Paragraph(emotion="contained anger", intensity=0.75, text=(
        "They said the ship went down because I let the lamp go dark. Forty years of nights, and they "
        "remember one. One night. I want them to say it to my face.")),
    Paragraph(emotion="tender", intensity=0.4, text=(
        "Maria used to hum while she mended the nets. I can still hear it when the wind drops, a little "
        "tune with no name, and for a moment the tower feels like a house again.")),
]


def bench_paragraphs(script: Path | None = None, limit: int | None = None) -> list[Paragraph]:
    pars = BENCH_PARAGRAPHS if script is None else [p for s in read_script(script) for p in s.paragraphs]
    return pars[:limit] if limit else pars


def _gpu_peak_gb() -> float | None:
    try:
        import torch  # noqa: PLC0415

        if torch.cuda.is_available():
            return round(torch.cuda.max_memory_allocated() / 1e9, 2)
    except ImportError:
        pass
    return None


def run_bench(backend: TTSBackend, paragraphs: list[Paragraph], out_dir: Path, seed: int = 1234,
              pause_ms: int = 350) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    backend.load()
    load_s = time.perf_counter() - t0
    rows = []
    for i, par in enumerate(paragraphs, 1):
        sr = backend.sample_rate
        pieces, synth = [], 0.0
        for c, text in enumerate(chunk_paragraph(par.text, backend.max_chars, backend.max_sentences)):
            if c:
                pieces.append(A.silence(pause_ms, sr))
            t = time.perf_counter()
            audio = backend.synthesize(Line(text, par.emotion, par.intensity, seed + i * 101 + c, c == 0))
            synth += time.perf_counter() - t
            pieces.append(A.fade(A.trim(audio, sr), sr))
        out = np.concatenate(pieces) if pieces else np.zeros(0, dtype=np.float32)
        out = A.normalize(out, sr)
        name = f"{i:02d}_{par.emotion.replace(' ', '-')}.wav"
        A.write_wav(out_dir / name, out, sr, 24)
        dur = out.size / sr
        rows.append({"file": name, "emotion": par.emotion, "intensity": par.intensity, "text": par.text,
                     "audio_s": round(dur, 2), "synth_s": round(synth, 2),
                     "rtf": round(synth / dur, 3) if dur else None})
    total_audio = sum(r["audio_s"] for r in rows)
    total_synth = sum(r["synth_s"] for r in rows)
    metrics = {
        "backend": backend.name,
        "cache_key": backend.cache_key(),
        "load_s": round(load_s, 1),
        "audio_s": round(total_audio, 1),
        "synth_s": round(total_synth, 1),
        "rtf": round(total_synth / total_audio, 3) if total_audio else None,
        "audio_hours_per_gpu_hour": round(total_audio / total_synth, 2) if total_synth else None,
        "gpu_peak_gb": _gpu_peak_gb(),
        "python": platform.python_version(),
        "paragraphs": rows,
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    return metrics


def make_blind_test(bench_root: Path, out_dir: Path, seed: int | None = None) -> Path:
    """Copy every backend's files into one folder with random names, plus a scoring sheet.

    The answer key goes to a separate file so you can listen without knowing the model.
    """
    rng = random.Random(seed)
    items = []
    for metrics_file in sorted(bench_root.glob("*/metrics.json")):
        metrics = json.loads(metrics_file.read_text(encoding="utf-8"))
        for row in metrics["paragraphs"]:
            items.append((metrics["backend"], metrics_file.parent / row["file"], row))
    if not items:
        raise FileNotFoundError(f"no */metrics.json under {bench_root}")
    rng.shuffle(items)
    out_dir.mkdir(parents=True, exist_ok=True)
    key_rows, sheet_rows = [], []
    for n, (backend, src, row) in enumerate(items, 1):
        name = f"clip_{n:03d}.wav"
        shutil.copyfile(src, out_dir / name)
        key_rows.append({"clip": name, "backend": backend, "source": src.name})
        sheet_rows.append({"clip": name, "intended_emotion": row["emotion"], "text": row["text"],
                           "emotion_1to5": "", "naturalness_1to5": "", "voice_quality_1to5": "", "notes": ""})
    with (out_dir / "scoring_sheet.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(sheet_rows[0]))
        w.writeheader()
        w.writerows(sheet_rows)
    with (out_dir / "ANSWER_KEY_do_not_open.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(key_rows[0]))
        w.writeheader()
        w.writerows(key_rows)
    return out_dir


def score_blind_test(blind_dir: Path) -> list[dict]:
    """Join the filled scoring sheet with the answer key: mean scores per backend."""
    with (blind_dir / "scoring_sheet.csv").open(encoding="utf-8") as fh:
        sheet = {r["clip"]: r for r in csv.DictReader(fh)}
    with (blind_dir / "ANSWER_KEY_do_not_open.csv").open(encoding="utf-8") as fh:
        key = {r["clip"]: r["backend"] for r in csv.DictReader(fh)}
    agg: dict[str, dict[str, list[float]]] = {}
    for clip, row in sheet.items():
        b = key.get(clip)
        if not b:
            continue
        for col in ("emotion_1to5", "naturalness_1to5", "voice_quality_1to5"):
            try:
                agg.setdefault(b, {}).setdefault(col, []).append(float(row[col]))
            except (TypeError, ValueError):
                pass
    result = []
    for b, cols in sorted(agg.items()):
        result.append({"backend": b, **{c: round(sum(v) / len(v), 2) for c, v in cols.items() if v}})
    return result
