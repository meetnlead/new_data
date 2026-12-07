"""Voice a script into DAW-ready WAV files, resumable at chunk level.

Layout of `out_dir`:
  chunks/0001/<hash>.wav   raw TTS output per chunk (cache; keyed by text+emotion+voice+backend)
  segments/0001.wav        assembled, normalised segment (48 kHz / 24-bit by default)
  segments/0001.json       paragraph offsets, QA results, fingerprint
  full_take.wav            all segments with segment pauses (rebuilt by export())
  audios/audio_01.wav      instead of full_take.wav when the context has an episode plan: one take per
                           planned audio (a 24 h single file would weigh ~12 GB), with its own .srt
  markers.csv, subtitles.srt, manifest.json
"""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf

from ..context import Context
from ..script.models import Segment, dump_json
from ..tts.base import Line, TTSBackend
from . import audio as A
from .chunker import chunk_paragraph
from .qa import QAConfig, check

log = logging.getLogger(__name__)


class TimeBudgetExceeded(RuntimeError):
    """Raised when the render deadline passes (e.g. before a Kaggle session is killed)."""


@dataclass
class RenderStats:
    audio_s: float = 0.0
    synth_s: float = 0.0
    chunks: int = 0
    cached: int = 0
    retries: int = 0
    failed_qa: int = 0
    warnings: list[str] = field(default_factory=list)

    @property
    def rtf(self) -> float | None:
        """Synthesis time / audio time (lower is faster; < 1 is faster than real time)."""
        return round(self.synth_s / self.audio_s, 3) if self.audio_s > 0 and self.synth_s > 0 else None


def _hash(*parts: object) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode("utf-8")).hexdigest()[:16]


def timecode(seconds: float, sep: str = ".") -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


class Renderer:
    def __init__(self, ctx: Context, backend: TTSBackend, out_dir: Path, *, qa: QAConfig | None = None,
                 max_retries: int = 2, deadline: float | None = None):
        self.ctx = ctx
        self.backend = backend
        self.out_dir = Path(out_dir)
        self.qa = qa or QAConfig(words_per_minute=ctx.words_per_minute)
        self.max_retries = max_retries
        self.deadline = deadline  # time.monotonic() value
        self.stats = RenderStats()

    # ---- helpers ---------------------------------------------------------------------------------
    def _check_deadline(self) -> None:
        if self.deadline is not None and time.monotonic() > self.deadline:
            raise TimeBudgetExceeded("time budget reached")

    def fingerprint(self, seg: Segment) -> str:
        a = self.ctx.audio
        return _hash(self.backend.cache_key(), seg.model_dump_json(), self.ctx.pauses.model_dump_json(),
                     a.sample_rate, a.bit_depth, a.target_lufs, a.peak_dbfs, self.ctx.seed)

    def segment_paths(self, index: int) -> tuple[Path, Path]:
        base = self.out_dir / "segments" / f"{index:04d}"
        return base.with_suffix(".wav"), base.with_suffix(".json")

    def is_rendered(self, seg: Segment) -> bool:
        wav, meta = self.segment_paths(seg.index)
        if not (wav.exists() and meta.exists()):
            return False
        try:
            return json.loads(meta.read_text(encoding="utf-8")).get("fingerprint") == self.fingerprint(seg)
        except ValueError:
            return False

    # ---- synthesis -------------------------------------------------------------------------------
    def _voice_chunk(self, seg_index: int, line: Line) -> tuple[np.ndarray, dict]:
        cache_dir = self.out_dir / "chunks" / f"{seg_index:04d}"
        key = _hash(self.backend.cache_key(), line.text, line.emotion, line.intensity, line.seed)
        cached = cache_dir / f"{key}.wav"
        if cached.exists():
            audio, sr = A.read_wav(cached)
            if sr == self.backend.sample_rate:
                self.stats.cached += 1
                return audio, {"cached": True}
        best: tuple[float, np.ndarray, dict] | None = None
        for attempt in range(self.max_retries + 1):
            self._check_deadline()
            attempt_line = Line(line.text, line.emotion, line.intensity, line.seed + 7919 * attempt,
                                line.first_in_paragraph)
            t0 = time.perf_counter()
            audio = self.backend.synthesize(attempt_line)
            elapsed = time.perf_counter() - t0
            sr = self.backend.sample_rate
            self.stats.synth_s += elapsed
            self.stats.audio_s += audio.size / sr
            result = check(audio, sr, line.text, self.qa)
            info = {"attempt": attempt, "qa_ok": result.ok, "reasons": result.reasons, "duration_s": result.duration_s,
                    "expected_s": result.expected_s, "wer": result.wer, "synth_s": round(elapsed, 2)}
            if result.ok:
                best = (0.0, audio, info)
                break
            self.stats.retries += 1
            score = abs(np.log((result.duration_s + 1e-3) / (result.expected_s + 1e-3)))
            if best is None or score < best[0]:
                best = (score, audio, info)
            log.info("segment %d: chunk failed QA (%s), attempt %d", seg_index, "; ".join(result.reasons), attempt + 1)
        assert best is not None
        _, audio, info = best
        if not info["qa_ok"]:
            self.stats.failed_qa += 1
            msg = f"segment {seg_index}: kept a chunk that failed QA ({'; '.join(info['reasons'])}): {line.text[:60]}..."
            self.stats.warnings.append(msg)
            log.warning(msg)
        A.write_wav(cached, audio, self.backend.sample_rate, bit_depth=32)
        self.stats.chunks += 1
        return audio, info

    def render_segment(self, seg: Segment, force: bool = False) -> Path:
        wav_path, meta_path = self.segment_paths(seg.index)
        if not force and self.is_rendered(seg):
            log.info("segment %d already rendered, skipping", seg.index)
            return wav_path
        self.backend.load()
        sr = self.backend.sample_rate
        p = self.ctx.pauses
        pieces: list[np.ndarray] = []
        paragraphs_meta = []
        cursor = 0  # samples at backend rate
        for p_idx, par in enumerate(seg.paragraphs):
            if p_idx:
                pieces.append(A.silence(p.paragraph_ms, sr))
                cursor += pieces[-1].size
            start = cursor
            chunks = chunk_paragraph(par.text, self.backend.max_chars, self.backend.max_sentences)
            chunk_meta = []
            for c_idx, text in enumerate(chunks):
                if c_idx:
                    pieces.append(A.silence(p.sentence_ms, sr))
                    cursor += pieces[-1].size
                seed = self.ctx.seed + seg.index * 10007 + p_idx * 101 + c_idx
                line = Line(text, par.emotion, par.intensity, seed, first_in_paragraph=(c_idx == 0))
                audio, info = self._voice_chunk(seg.index, line)
                audio = A.fade(A.trim(audio, sr), sr)
                pieces.append(audio)
                cursor += audio.size
                chunk_meta.append({"text": text, **info})
            paragraphs_meta.append({"start_s": round(start / sr, 3), "end_s": round(cursor / sr, 3),
                                    "emotion": par.emotion, "intensity": par.intensity, "text": par.text,
                                    "chunks": chunk_meta})
        out = np.concatenate(pieces) if pieces else np.zeros(0, dtype=np.float32)
        a = self.ctx.audio
        out = A.resample(out, sr, a.sample_rate)
        out = A.normalize(out, a.sample_rate, a.target_lufs, a.peak_dbfs)
        A.write_wav(wav_path, out, a.sample_rate, a.bit_depth)
        dump_json(meta_path, {"index": seg.index, "act": seg.act, "audio": seg.audio, "stage": seg.stage,
                              "fingerprint": self.fingerprint(seg), "beat": seg.beat,
                              "drift": seg.drift, "duration_s": round(out.size / a.sample_rate, 3),
                              "backend": self.backend.name, "voice": self.backend.character.voice,
                              "paragraphs": paragraphs_meta})
        log.info("segment %d rendered: %.1fs of audio", seg.index, out.size / a.sample_rate)
        return wav_path

    def render(self, segments: Iterable[Segment], force: bool = False) -> None:
        for seg in segments:
            self.render_segment(seg, force=force)

    # ---- export ----------------------------------------------------------------------------------
    def export(self, full_take: bool = True) -> dict:
        """Rebuild the takes, markers.csv, subtitles.srt and manifest.json from rendered segments.

        Without an episode plan there is one take (full_take.wav). With one, segments are grouped by
        their planned audio into audios/audio_NN.wav, and marker times are relative to each take.
        """
        seg_dir = self.out_dir / "segments"
        metas = []
        for meta_path in sorted(seg_dir.glob("[0-9][0-9][0-9][0-9].json")):
            wav = meta_path.with_suffix(".wav")
            if wav.exists():
                metas.append((json.loads(meta_path.read_text(encoding="utf-8")), wav))
        groups: dict[int, list] = {}
        for meta, wav in metas:
            groups.setdefault(int(meta.get("audio") or 0), []).append((meta, wav))
        by_audio = any(groups) and set(groups) != {0}
        a = self.ctx.audio
        gap = A.silence(self.ctx.pauses.segment_ms, a.sample_rate)
        markers, srt, takes, cue_rows = [], [], [], []
        cues = self._cue_patterns()
        t_total = 0.0
        for audio_no, items in sorted(groups.items()):
            if by_audio:
                take = self.out_dir / "audios" / f"audio_{audio_no:02d}.wav"
            else:
                take = self.out_dir / "full_take.wav"
            take_srt: list[tuple[float, float, str]] = []
            t = self._write_take(take if full_take else None, items, gap, markers, take_srt)
            if by_audio:
                take.parent.mkdir(parents=True, exist_ok=True)
                self._write_srt(take.with_suffix(".srt"), take_srt)
                takes.append({"audio": audio_no, "file": f"audios/{take.name}", "duration_s": round(t, 3),
                              "duration": timecode(t)})
            take_name = (f"audios/{take.name}" if by_audio else take.name)
            for s0, s1, text in take_srt:
                for name, pattern in cues.items():
                    if pattern.search(text):
                        cue_rows.append({"cue": name, "take": take_name, "start": timecode(s0), "end": timecode(s1),
                                         "start_s": round(s0, 3), "end_s": round(s1, 3), "text": text})
            srt += [(t_total + s0, t_total + s1, text) for s0, s1, text in take_srt]
            t_total += t + (gap.size / a.sample_rate if by_audio else 0.0)
        t = t_total
        with (self.out_dir / "markers.csv").open("w", newline="", encoding="utf-8") as fh:
            fields = ["audio", "segment", "stage", "start", "end", "start_s", "duration_s", "drift", "beat",
                      "first_words", "file", "take"]
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            w.writerows(markers)
        self._write_srt(self.out_dir / "subtitles.srt", srt)
        if cues:
            with (self.out_dir / "cues.csv").open("w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=["cue", "take", "start", "end", "start_s", "end_s", "text"])
                w.writeheader()
                w.writerows(cue_rows)
        manifest = {
            "title": self.ctx.title,
            "backend": self.backend.name,
            "voice": self.backend.character.voice,
            "segments": len(metas),
            "total_s": round(t, 3),
            "total": timecode(t),
            "takes": takes,
            "sample_rate": a.sample_rate,
            "bit_depth": a.bit_depth,
            "this_run": {"chunks": self.stats.chunks, "cached": self.stats.cached, "retries": self.stats.retries,
                         "failed_qa": self.stats.failed_qa, "rtf": self.stats.rtf, "warnings": self.stats.warnings},
        }
        dump_json(self.out_dir / "manifest.json", manifest)
        return manifest

    def _write_take(self, path: Path | None, items: list, gap: np.ndarray, markers: list, srt: list) -> float:
        """Concatenate rendered segments into one WAV (streamed); return its duration in seconds."""
        a = self.ctx.audio
        writer = None
        tmp = path.with_name(path.stem + ".part.wav") if path else None
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            writer = sf.SoundFile(str(tmp), "w", samplerate=a.sample_rate, channels=1,
                                  subtype=A.SUBTYPES.get(a.bit_depth, "PCM_24"))
        t = 0.0
        try:
            for i, (meta, wav) in enumerate(items):
                if i:
                    if writer:
                        writer.write(gap)
                    t += gap.size / a.sample_rate
                info = sf.info(str(wav))
                duration = info.frames / info.samplerate
                first_words = " ".join(meta["paragraphs"][0]["text"].split()[:10]) if meta["paragraphs"] else ""
                markers.append({"audio": meta.get("audio", 0), "segment": meta["index"], "stage": meta.get("stage", ""),
                                "start": timecode(t), "end": timecode(t + duration), "start_s": round(t, 3),
                                "duration_s": round(duration, 3), "drift": meta.get("drift"),
                                "beat": meta.get("beat", ""), "first_words": first_words,
                                "file": f"segments/{wav.name}",
                                "take": path.relative_to(self.out_dir).as_posix() if path else ""})
                for par in meta["paragraphs"]:
                    srt.append((t + par["start_s"], t + par["end_s"], par["text"]))
                if writer:
                    data, _ = A.read_wav(wav)
                    writer.write(data)
                t += duration
        finally:
            if writer:
                writer.close()
                tmp.replace(path)
        return t

    def _cue_patterns(self) -> dict:
        ep = self.ctx.episode
        if not ep or not ep.cues:
            return {}
        return {name: re.compile(r"\b(" + "|".join(re.escape(k) for k in words) + r")\b", re.I)
                for name, words in ep.cues.items() if words}

    @staticmethod
    def _write_srt(path: Path, entries: list[tuple[float, float, str]]) -> None:
        lines = []
        for n, (start, end, text) in enumerate(entries, 1):
            lines += [str(n), f"{timecode(start, ',')} --> {timecode(end, ',')}", text, ""]
        path.write_text("\n".join(lines), encoding="utf-8")
