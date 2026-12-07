"""Keep Bark loaded and voice each new or edited clip of a session as soon as it appears in clips.jsonl.

    python tools/clip_worker.py --clips examples/vesper/s01/clips.jsonl --out out/vesper_s01

No notebook, no queue, no model reload: the models load once (about two minutes on CPU) and every clip after
that costs only its own synthesis. Each clip lands in --out as <prefix>_<NNN>_<met>.wav (48 kHz / 24-bit,
-19 LUFS, the context's audio settings), and registro.csv gets one row per take. Every chunk is transcribed
with faster-whisper and re-voiced with another seed if it fails QA. Editing a clip's text re-voices it.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import shutil
import time
from pathlib import Path

os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")

from monologos.context import load_context  # noqa: E402
from monologos.render.qa import QAConfig, whisper_transcriber  # noqa: E402
from monologos.render.renderer import Renderer  # noqa: E402
from monologos.script.models import read_script  # noqa: E402
from monologos.tts import get_backend  # noqa: E402

log = logging.getLogger("clip_worker")


def clip_file(prefix: str, index: int, met: str) -> str:
    return f"{prefix}_{index:03d}" + (f"_{''.join(c for c in met if c.isalnum())}" if met else "") + ".wav"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--context", default="examples/vesper/vesper.yaml")
    ap.add_argument("--clips", default="examples/vesper/s01/clips.jsonl")
    ap.add_argument("--out", default="out/vesper_s01")
    ap.add_argument("--prefix", default="vesper_s01")
    ap.add_argument("--qa-whisper", default="base.en", help="faster-whisper model for chunk QA ('' to skip)")
    ap.add_argument("--max-wer", type=float, default=0.25)
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--threads", type=int, default=os.cpu_count() or 4)
    ap.add_argument("--poll", type=float, default=2.0)
    ap.add_argument("--max-sentences", type=int, default=4,
                    help="sentences per Bark generation: a micro-clip under 200 characters reads as one breath")
    ap.add_argument("--start", type=int, default=1, help="ignore clips before this index (already approved)")
    ap.add_argument("--once", action="store_true", help="voice what is pending and exit")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    import torch  # noqa: PLC0415

    torch.set_num_threads(args.threads)
    out = Path(args.out)
    work = out / ".work"
    out.mkdir(parents=True, exist_ok=True)
    ctx = load_context(args.context)
    backend = get_backend(ctx)
    backend.max_sentences = args.max_sentences
    qa = QAConfig(words_per_minute=ctx.words_per_minute, max_wer=args.max_wer)
    if args.qa_whisper:
        qa.transcriber = whisper_transcriber(args.qa_whisper, device="cpu")
    renderer = Renderer(ctx, backend, work, qa=qa, max_retries=args.retries)
    t = time.time()
    backend.load()
    log.info("bark loaded in %.0fs; watching %s", time.time() - t, args.clips)
    registry = out / "registro.csv"
    if not registry.exists():
        registry.write_text("clip,file,met,stage,duration_s,synth_s,rtf,chunks,retries,worst_wer,qa_failed,text\n")
    clips = Path(args.clips)
    while True:
        try:
            segments = read_script(clips)
        except ValueError as exc:  # a half-written line: wait for the next save
            log.warning("%s", exc)
            segments = []
        for seg in (s for s in segments if s.index >= args.start):
            dest = out / clip_file(args.prefix, seg.index, seg.met)
            if dest.exists() and renderer.is_rendered(seg):
                continue
            t = time.time()
            wav = renderer.render_segment(seg, force=dest.exists())
            synth = time.time() - t
            shutil.copy(wav, dest)
            meta = json.loads(wav.with_suffix(".json").read_text())
            chunks = [c for p in meta["paragraphs"] for c in p["chunks"]]
            wers = [c["wer"] for c in chunks if c.get("wer") is not None]
            row = [seg.index, dest.name, seg.met, seg.stage, meta["duration_s"], round(synth, 1),
                   round(synth / max(meta["duration_s"], 0.1), 1), len(chunks), sum(c.get("attempt", 0) for c in chunks),
                   max(wers) if wers else "", sum(not c.get("qa_ok", True) for c in chunks),
                   " ".join(p.text for p in seg.paragraphs)]
            with registry.open("a", newline="", encoding="utf-8") as fh:
                csv.writer(fh).writerow(row)
            log.info("clip %d -> %s (%.1fs of audio in %.0fs, worst WER %s)", seg.index, dest.name,
                     meta["duration_s"], synth, row[9])
        if args.once:
            return
        time.sleep(args.poll)


if __name__ == "__main__":
    main()
