"""Audio post-processing: trimming, pauses, fades, resampling, loudness, WAV writing."""

from __future__ import annotations

from math import gcd
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

SUBTYPES = {16: "PCM_16", 24: "PCM_24", 32: "FLOAT"}


def silence(ms: float, sr: int) -> np.ndarray:
    return np.zeros(max(0, int(sr * ms / 1000)), dtype=np.float32)


def trim(audio: np.ndarray, sr: int, threshold_db: float = -45.0, keep_ms: float = 60.0) -> np.ndarray:
    """Remove leading/trailing silence, keeping a short natural margin."""
    if audio.size == 0:
        return audio
    frame = max(1, int(sr * 0.01))
    n = audio.size // frame
    if n == 0:
        return audio
    rms = np.sqrt(np.mean(audio[: n * frame].reshape(n, frame) ** 2, axis=1) + 1e-12)
    loud = np.where(20 * np.log10(rms) > threshold_db)[0]
    if loud.size == 0:
        return audio[:0]
    keep = int(sr * keep_ms / 1000)
    start = max(0, loud[0] * frame - keep)
    end = min(audio.size, (loud[-1] + 1) * frame + keep)
    return audio[start:end]


def fade(audio: np.ndarray, sr: int, ms: float = 12.0) -> np.ndarray:
    n = min(int(sr * ms / 1000), audio.size // 2)
    if n <= 0:
        return audio
    out = audio.copy()
    ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
    out[:n] *= ramp
    out[-n:] *= ramp[::-1]
    return out


def resample(audio: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out or audio.size == 0:
        return audio.astype(np.float32)
    g = gcd(sr_in, sr_out)
    return resample_poly(audio, sr_out // g, sr_in // g).astype(np.float32)


def rms_dbfs(audio: np.ndarray) -> float:
    if audio.size == 0:
        return -120.0
    return float(20 * np.log10(np.sqrt(np.mean(audio**2)) + 1e-12))


def normalize(audio: np.ndarray, sr: int, target_lufs: float = -19.0, peak_dbfs: float = -1.0) -> np.ndarray:
    """Loudness-normalise (EBU R128 via pyloudnorm when the clip is long enough), then cap the peak."""
    if audio.size == 0:
        return audio
    gain_db = None
    if audio.size >= int(0.5 * sr):
        try:
            import pyloudnorm  # noqa: PLC0415

            loudness = pyloudnorm.Meter(sr).integrated_loudness(audio.astype(np.float64))
            if np.isfinite(loudness):
                gain_db = target_lufs - loudness
        except Exception:  # noqa: BLE001 - fall back to RMS below
            gain_db = None
    if gain_db is None:
        gain_db = target_lufs - rms_dbfs(audio)
    out = audio * (10 ** (gain_db / 20))
    peak = float(np.max(np.abs(out)))
    ceiling = 10 ** (peak_dbfs / 20)
    if peak > ceiling:
        out *= ceiling / peak
    return out.astype(np.float32)


def write_wav(path: Path, audio: np.ndarray, sr: int, bit_depth: int = 24) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.stem + ".part.wav")
    sf.write(str(tmp), np.clip(audio, -1.0, 1.0), sr, subtype=SUBTYPES.get(bit_depth, "PCM_24"))
    tmp.replace(path)


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    data, sr = sf.read(str(path), dtype="float32", always_2d=False)
    if data.ndim > 1:
        data = data.mean(axis=1)
    return data, sr
