"""Radio treatment of guion/traspaso.md: white static added before filtering, double high-pass and low-pass,
compression; each transmission opens with a 1.25 kHz beep (0.11 s) and closes with a static cut (0.12 s)."""
from __future__ import annotations

import os
import subprocess
import tempfile

import numpy as np
import soundfile as sf

SR = 48000


def _ffmpeg(args: list[str]) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def to_48k(audio: np.ndarray, sr: int) -> np.ndarray:
    if sr == SR:
        return audio.astype("float32")
    t = np.arange(0, len(audio), sr / SR)
    return np.interp(t, np.arange(len(audio)), audio).astype("float32")


def treat(audio48: np.ndarray, cfg: dict) -> tuple[np.ndarray, np.ndarray]:
    """Return (radio voice, closing static burst) for one line, given a radio treatment from voces.yaml."""
    band = f"highpass=f={cfg['hp']},highpass=f={cfg['hp']},lowpass=f={cfg['lp']},lowpass=f={cfg['lp']}"
    with tempfile.TemporaryDirectory() as tmp:
        dry, wet, burst = (os.path.join(tmp, n) for n in ("dry.wav", "wet.wav", "burst.wav"))
        sf.write(dry, audio48, SR, subtype="FLOAT")
        _ffmpeg(["-i", dry, "-f", "lavfi", "-i", f"anoisesrc=color=white:amplitude={cfg['estatica']}:sample_rate={SR}",
                 "-filter_complex", f"[0][1]amix=inputs=2:duration=first:normalize=0,{band},{cfg['extra']}",
                 "-ac", "1", "-c:a", "pcm_f32le", wet])
        _ffmpeg(["-f", "lavfi", "-i", f"anoisesrc=color=white:amplitude=0.25:sample_rate={SR}:duration=0.12",
                 "-af", f"{band},afade=t=out:st=0.06:d=0.06", "-ac", "1", "-c:a", "pcm_f32le", burst])
        return sf.read(wet, dtype="float32")[0], sf.read(burst, dtype="float32")[0]


def beep() -> np.ndarray:
    t = np.arange(int(0.11 * SR)) / SR
    env = np.minimum(1, np.minimum(t, t[-1] - t) / 0.005)
    return (0.22 * np.sin(2 * np.pi * 1250 * t) * env).astype("float32")


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(seconds * SR), "float32")


def montage(parts: list[tuple[np.ndarray, np.ndarray]], gap_s: float = 0.35, head_s: float = 0.3,
            tail_s: float = 0.5) -> np.ndarray:
    """parts = [(radio voice, burst), ...] in speaking order -> one transmission at 48 kHz, peak at most -1 dBFS."""
    out = [silence(head_s)]
    for k, (voice, burst) in enumerate(parts):
        if k:
            out.append(silence(gap_s))
        out += [beep(), silence(0.06), voice, burst]
    out.append(silence(tail_s))
    mix = np.concatenate(out)
    peak = float(np.abs(mix).max()) if len(mix) else 0.0
    return mix * (0.89 / peak) if peak > 0.89 else mix
