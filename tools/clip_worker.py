"""Keep Bark loaded and voice each new or edited clip of a session as soon as it appears in clips.jsonl.

    python tools/clip_worker.py --clips examples/vesper/s01/clips.jsonl --out out/vesper_s01 --start 32

No notebook, no queue, no model reload: the models load once and every clip after that costs only its own
synthesis. Each clip lands in --out as <prefix>_<NNN>_<met>[_<speaker>].wav (48 kHz / 24-bit, -19 LUFS, the
context's audio settings, with a little silence at both ends for editing), and registro.csv gets one row per take.
Every chunk is transcribed with faster-whisper and re-voiced with another seed if it fails QA.

Per clip, clips.jsonl may set:
  "tts": {"text_temp": 0.85, ...}   TTS options for this clip only; "take": 1, 2... voices the same text again
                                    with other seeds (a new take without editing the text)
  "speaker": "meridian"             a voice from the context's `voices:` table (default: the narrator)
Editing a clip's text, options or speaker re-voices it.

The Bark history of each kept single-generation take is saved in <out>/voces/<clip>.npz; pass one as --voice to
make an approved take the reference voice (timbre and cadence) of the narrator.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import time
from pathlib import Path

import numpy as np

os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")

from monologos.context import load_context  # noqa: E402
from monologos.render.qa import QAConfig, whisper_transcriber  # noqa: E402
from monologos.render.renderer import Renderer  # noqa: E402
from monologos.script.models import Segment, read_script  # noqa: E402
from monologos.tts import get_backend  # noqa: E402

log = logging.getLogger("clip_worker")

REGISTRY_HEADER = ("clip,file,met,stage,speaker,duration_s,synth_s,rtf,chunks,retries,worst_wer,qa_failed,"
                   "text_temp,voice,text\n")


def clip_file(prefix: str, seg: Segment) -> str:
    met = "".join(c for c in seg.met if c.isalnum())
    return (f"{prefix}_{seg.index:03d}" + (f"_{met}" if met else "") + (f"_{seg.speaker}" if seg.speaker else "")
            + ".wav")


def apply_clip_settings(backend, base_options: dict, voices: dict[str, str], narrator_voice: str,
                        seg: Segment) -> None:
    """Point the backend at this clip's voice and options (before fingerprinting or rendering it)."""
    if seg.speaker and seg.speaker not in voices:
        raise ValueError(f"clip {seg.index}: unknown speaker {seg.speaker!r}; add it to `voices:` in the context")
    backend.options = {**base_options, **seg.tts}
    backend.character.voice = voices[seg.speaker] if seg.speaker else narrator_voice


def pad_wav(src: Path, dest: Path, head_s: float, tail_s: float) -> float:
    """Copy src to dest with silence added at both ends; returns the new duration in seconds."""
    import soundfile as sf  # noqa: PLC0415

    audio, sr = sf.read(src, dtype="float32")
    info = sf.info(src)
    pad = [(int(head_s * sr), int(tail_s * sr))] + ([(0, 0)] if audio.ndim > 1 else [])
    audio = np.pad(audio, pad)
    sf.write(dest, audio, sr, subtype=info.subtype)
    return audio.shape[0] / sr


def quantize_bark_int8() -> None:
    """Dynamic int8 quantization of the three Bark GPT models (CPU only): faster, to be judged by ear."""
    import torch  # noqa: PLC0415
    from bark.generation import models  # noqa: PLC0415

    for key in ("text", "coarse", "fine"):
        entry = models[key]
        model = entry["model"] if isinstance(entry, dict) else entry
        torch.ao.quantization.quantize_dynamic(model, {torch.nn.Linear}, dtype=torch.qint8, inplace=True)


def kept_seed(ctx_seed: int, seg: Segment, attempt: int) -> int:
    """Seed of the kept take of a single-chunk clip (mirrors Renderer.render_segment / _voice_chunk)."""
    return ctx_seed + seg.index * 10007 + 7919 * attempt


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--context", default="examples/vesper/vesper.yaml")
    ap.add_argument("--clips", default="examples/vesper/s01/clips.jsonl")
    ap.add_argument("--out", default="out/vesper_s01")
    ap.add_argument("--prefix", default="vesper_s01")
    ap.add_argument("--voice", help="narrator voice: a Bark preset or an .npz saved in <out>/voces")
    ap.add_argument("--qa-whisper", default="base.en", help="faster-whisper model for chunk QA ('' to skip)")
    ap.add_argument("--max-wer", type=float, default=0.25)
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--threads", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--poll", type=float, default=2.0)
    ap.add_argument("--max-sentences", type=int, default=8,
                    help="sentences per Bark generation: a clip of 12-14 s reads as one breath")
    ap.add_argument("--max-chars", type=int, default=230, help="characters per Bark generation")
    ap.add_argument("--head", type=float, default=0.25, help="seconds of silence before the voice")
    ap.add_argument("--tail", type=float, default=0.6, help="seconds of silence after the voice")
    ap.add_argument("--int8", action=argparse.BooleanOptionalAction, default=True,
                    help="int8 dynamic quantization on CPU: about 4x faster, approved by ear (--no-int8 to disable)")
    ap.add_argument("--start", type=int, default=1, help="ignore clips before this index (already approved)")
    ap.add_argument("--only", type=int, nargs="+", help="voice only these clips")
    ap.add_argument("--once", action="store_true", help="voice what is pending and exit")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    import torch  # noqa: PLC0415

    torch.set_num_threads(args.threads)
    out = Path(args.out)
    work = out / ".work"
    (out / "voces").mkdir(parents=True, exist_ok=True)
    ctx = load_context(args.context)
    backend = get_backend(ctx)
    backend.max_sentences = args.max_sentences
    backend.max_chars = args.max_chars
    narrator_voice = args.voice or ctx.character.voice
    base_seed = ctx.seed
    base_options = dict(backend.options)
    if args.int8:
        base_options["int8"] = True  # part of the cache key: quantized takes never mix with full-precision ones
    qa = QAConfig(words_per_minute=ctx.words_per_minute, max_wer=args.max_wer)
    if args.qa_whisper:
        qa.transcriber = whisper_transcriber(args.qa_whisper, device="cpu")
    renderer = Renderer(ctx, backend, work, qa=qa, max_retries=args.retries)
    t = time.time()
    backend.load()
    if args.int8:
        quantize_bark_int8()
    log.info("bark loaded in %.0fs%s; narrator voice %s; watching %s", time.time() - t,
             " (int8)" if args.int8 else "", narrator_voice, args.clips)
    registry = out / "registro.csv"
    if not registry.exists() or not registry.read_text(encoding="utf-8").startswith(REGISTRY_HEADER[:40]):
        if registry.exists():
            registry.rename(out / f"registro_{int(time.time())}.csv")
        registry.write_text(REGISTRY_HEADER, encoding="utf-8")
    clips = Path(args.clips)
    while True:
        try:
            segments = read_script(clips)
        except ValueError as exc:  # a half-written line: wait for the next save
            log.warning("%s", exc)
            segments = []
        for seg in segments:
            if seg.index < args.start or (args.only and seg.index not in args.only):
                continue
            ctx.seed = base_seed + 1000 * int(seg.tts.get("take", 0))
            try:
                apply_clip_settings(backend, base_options, ctx.voices, narrator_voice, seg)
            except ValueError as exc:
                log.error("%s", exc)
                continue
            dest = out / clip_file(args.prefix, seg)
            if dest.exists() and renderer.is_rendered(seg):
                continue
            t = time.time()
            wav = renderer.render_segment(seg, force=dest.exists())
            synth = time.time() - t
            duration = pad_wav(wav, dest, args.head, args.tail)
            meta = json.loads(wav.with_suffix(".json").read_text())
            chunks = [c for p in meta["paragraphs"] for c in p["chunks"]]
            if len(chunks) > 1:
                log.warning("clip %d was split into %d generations: shorten it for one take", seg.index, len(chunks))
            elif not chunks[0].get("cached"):
                history = backend.histories.get(kept_seed(ctx.seed, seg, chunks[0].get("attempt", 0)))
                if history is not None:
                    np.savez(out / "voces" / dest.with_suffix(".npz").name, **history)
            wers = [c["wer"] for c in chunks if c.get("wer") is not None]
            row = [seg.index, dest.name, seg.met, seg.stage, seg.speaker or "narrator", round(duration, 2),
                   round(synth, 1), round(synth / max(meta["duration_s"], 0.1), 1), len(chunks),
                   sum(c.get("attempt", 0) for c in chunks), max(wers) if wers else "",
                   sum(not c.get("qa_ok", True) for c in chunks), backend.options.get("text_temp", 0.7),
                   Path(backend.character.voice).name, " ".join(p.text for p in seg.paragraphs)]
            with registry.open("a", newline="", encoding="utf-8") as fh:
                csv.writer(fh).writerow(row)
            log.info("clip %d -> %s (%.1fs of audio in %.0fs, worst WER %s)", seg.index, dest.name,
                     meta["duration_s"], synth, row[10])
        if args.once:
            return
        time.sleep(args.poll)


if __name__ == "__main__":
    main()
