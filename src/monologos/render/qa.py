"""Cheap automatic checks to catch TTS failures (hallucinations, silence, runaway audio)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

from .audio import rms_dbfs


@dataclass
class QAResult:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    duration_s: float = 0.0
    expected_s: float = 0.0
    wer: float | None = None


@dataclass
class QAConfig:
    words_per_minute: float = 140.0
    min_ratio: float = 0.45  # actual/expected duration below this -> words were skipped
    max_ratio: float = 2.3  # above this -> babbling, music, or repeated words
    min_rms_db: float = -50.0
    max_wer: float = 0.45  # only used when a transcriber is available
    transcriber: object | None = None  # callable(audio, sr) -> str


_NUMBER_WORDS = {
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
    "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty", "thirty", "forty",
    "fifty", "sixty", "seventy", "eighty", "ninety", "hundred", "thousand", "million",
}


# Hesitations are part of the performance (a pilot thinking aloud), whether written or improvised by the voice.
_FILLERS = {"uh", "um", "uhm", "umm", "hmm", "mm", "er", "erm", "ah", "eh", "oh"}


def _words(text: str) -> list[str]:
    # Transcribers write "112" where the script says "one hundred and twelve": ignore numbers on both sides.
    text = re.sub(r"\[[^\]]*\]|<[^>]*>", " ", text.lower())
    return [w for w in re.findall(r"[\w']+", text) if not w.isdigit() and w not in _NUMBER_WORDS and w not in _FILLERS]


def word_error_rate(reference: str, hypothesis: str) -> float:
    ref, hyp = _words(reference), _words(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h))
        prev = cur
    return prev[-1] / len(ref)


def check(audio: np.ndarray, sr: int, text: str, cfg: QAConfig) -> QAResult:
    # Duration counts every spoken word (numbers too) plus the written pauses and non-verbal tags.
    spoken = re.sub(r"\[[^\]]*\]|<[^>]*>", " ", text)
    n_words = max(1, len(re.findall(r"[\w']+", spoken)))
    expected = (n_words / cfg.words_per_minute * 60 + 0.5 * text.count("...")
                + 0.8 * len(re.findall(r"\[[^\]]*\]", text)))
    duration = audio.size / sr if sr else 0.0
    res = QAResult(ok=True, duration_s=round(duration, 2), expected_s=round(expected, 2))
    # Very short lines have unreliable timing; give them slack.
    lo = cfg.min_ratio if n_words >= 6 else cfg.min_ratio / 2
    hi = cfg.max_ratio if n_words >= 6 else cfg.max_ratio * 1.6
    if duration < expected * lo:
        res.reasons.append(f"too short ({duration:.1f}s vs ~{expected:.1f}s expected)")
    if duration > expected * hi + 1.0:
        res.reasons.append(f"too long ({duration:.1f}s vs ~{expected:.1f}s expected)")
    if rms_dbfs(audio) < cfg.min_rms_db:
        res.reasons.append("near silence")
    if cfg.transcriber is not None and not res.reasons:
        try:
            res.wer = round(word_error_rate(text, cfg.transcriber(audio, sr)), 3)
            if res.wer > cfg.max_wer:
                res.reasons.append(f"transcript mismatch (WER {res.wer:.2f})")
        except Exception:  # noqa: BLE001 - QA must never stop a long run
            res.wer = None
    res.ok = not res.reasons
    return res


def whisper_transcriber(model_size: str = "base.en", device: str = "auto"):
    """Optional faster-whisper based transcriber (pip install monologos[qa])."""
    from faster_whisper import WhisperModel  # noqa: PLC0415

    from .audio import resample  # noqa: PLC0415

    model = WhisperModel(model_size, device=device, compute_type="auto")

    def transcribe(audio: np.ndarray, sr: int) -> str:
        segments, _ = model.transcribe(resample(audio, sr, 16000), beam_size=1, vad_filter=False)
        return " ".join(s.text for s in segments)

    return transcribe
