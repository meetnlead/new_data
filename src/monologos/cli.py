"""Command line interface.

  monologos script  ctx.yaml          write the script (endless if total_minutes is null)
  monologos render  ctx.yaml          voice the script into WAV files
  monologos run     ctx.yaml          write + voice segment by segment (best for long batch jobs)
  monologos export  ctx.yaml          rebuild full_take.wav, markers.csv, subtitles.srt
  monologos voices  ctx.yaml          audition voice presets with one line of text
  monologos bench   ctx.yaml          Phase 0: voice the emotional test paragraphs + metrics
  monologos blind   bench_dir         build a blind listening test from several bench folders
  monologos score   blind_dir         average your scores per backend
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

import yaml

from .context import Context, load_context

log = logging.getLogger("monologos")


def _parse_opts(pairs: list[str] | None) -> dict:
    opts = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise SystemExit(f"--opt expects key=value, got {pair!r}")
        k, v = pair.split("=", 1)
        opts[k.strip()] = yaml.safe_load(v)
    return opts


def _out_dir(ctx: Context, args) -> Path:
    return Path(args.out) if args.out else Path("out") / ctx.slug


def _deadline(args) -> float | None:
    hours = getattr(args, "max_hours", None)
    return time.monotonic() + hours * 3600 if hours else None


def _load(args) -> Context:
    ctx = load_context(args.context)
    if getattr(args, "llm_model", None):
        ctx.llm.model = args.llm_model
    if getattr(args, "llm_provider", None):
        ctx.llm.provider = args.llm_provider
    if getattr(args, "seed", None) is not None:
        ctx.seed = args.seed
    if getattr(args, "minutes", None) is not None:
        ctx.total_minutes = args.minutes or None  # 0 -> endless
    return ctx


def _renderer(ctx: Context, args, out: Path):
    from .render.qa import QAConfig, whisper_transcriber
    from .render.renderer import Renderer
    from .tts import get_backend

    backend = get_backend(ctx, args.tts, _parse_opts(args.opt))
    qa = QAConfig(words_per_minute=ctx.words_per_minute)
    if args.qa_whisper:
        qa.transcriber = whisper_transcriber(args.qa_whisper)
    return Renderer(ctx, backend, out, qa=qa, max_retries=args.retries, deadline=_deadline(args))


def cmd_script(args) -> int:
    from .llm import get_llm
    from .script.generator import ScriptGenerator

    ctx = _load(args)
    out = _out_dir(ctx, args)
    gen = ScriptGenerator(ctx, get_llm(ctx.llm), out)
    deadline = _deadline(args)
    try:
        for seg in gen.generate(max_segments=args.segments):
            log.info("segment %d written (%d words, drift %.2f, %.1f min total): %s",
                     seg.index, seg.words, seg.drift, gen.minutes_written, seg.beat)
            if deadline and time.monotonic() > deadline:
                log.info("time budget reached")
                break
    except KeyboardInterrupt:
        log.info("stopped by user")
    print(f"script: {gen.script_path}  ({len(gen.segments)} segments, ~{gen.minutes_written:.1f} min)")
    return 0


def cmd_render(args) -> int:
    from .render.renderer import TimeBudgetExceeded
    from .script.models import read_script

    ctx = _load(args)
    out = _out_dir(ctx, args)
    segments = read_script(out / "script.jsonl")
    if not segments:
        raise SystemExit(f"no script found at {out / 'script.jsonl'}; run `monologos script` first")
    lo, hi = args.from_seg or 1, args.to_seg or segments[-1].index
    renderer = _renderer(ctx, args, out)
    try:
        renderer.render([s for s in segments if lo <= s.index <= hi], force=args.force)
    except (TimeBudgetExceeded, KeyboardInterrupt) as exc:
        log.info("render interrupted (%s); exporting what is done", type(exc).__name__)
    manifest = renderer.export(full_take=not args.no_full_take)
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


def cmd_run(args) -> int:
    from .llm import get_llm
    from .render.renderer import TimeBudgetExceeded
    from .script.generator import ScriptGenerator

    ctx = _load(args)
    out = _out_dir(ctx, args)
    gen = ScriptGenerator(ctx, get_llm(ctx.llm), out)
    renderer = _renderer(ctx, args, out)
    try:
        renderer.render(gen.segments)  # finish anything pending from a previous session
        for seg in gen.generate(max_segments=args.segments):
            log.info("segment %d written (%d words, drift %.2f): %s", seg.index, seg.words, seg.drift, seg.beat)
            renderer.render_segment(seg)
            if args.export_every and seg.index % args.export_every == 0:
                renderer.export(full_take=False)
    except (TimeBudgetExceeded, KeyboardInterrupt) as exc:
        log.info("run interrupted (%s); exporting what is done", type(exc).__name__)
    manifest = renderer.export(full_take=not args.no_full_take)
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


def cmd_export(args) -> int:
    from .render.renderer import Renderer
    from .tts import get_backend

    ctx = _load(args)
    out = _out_dir(ctx, args)
    manifest = Renderer(ctx, get_backend(ctx, args.tts, _parse_opts(args.opt)), out).export(not args.no_full_take)
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


def cmd_voices(args) -> int:
    from .render import audio as A
    from .tts import get_backend
    from .tts.base import Line

    ctx = _load(args)
    name = (args.tts or ctx.tts.backend).lower()
    voices = args.voices or ([f"v2/{ctx.language}_speaker_{i}" for i in range(10)] if name == "bark" else None)
    if not voices:
        raise SystemExit("pass --voices v1 v2 ... for this backend")
    out = Path(args.out) if args.out else Path("out") / "voices" / name
    for v in voices:
        ctx.character.voice = v
        backend = get_backend(ctx, name, _parse_opts(args.opt))
        audio = backend.synthesize(Line(args.text, args.emotion, args.intensity, ctx.seed))
        path = out / f"{v.replace('/', '_')}.wav"
        A.write_wav(path, A.normalize(audio, backend.sample_rate), backend.sample_rate, 24)
        print(path)
    return 0


def cmd_bench(args) -> int:
    from .bench import bench_paragraphs, run_bench
    from .tts import get_backend

    ctx = _load(args)
    backend = get_backend(ctx, args.tts, _parse_opts(args.opt))
    out = Path(args.out) if args.out else Path("out") / "bench" / (args.label or backend.name)
    pars = bench_paragraphs(Path(args.script) if args.script else None, args.limit)
    metrics = run_bench(backend, pars, out, seed=ctx.seed)
    summary = {k: v for k, v in metrics.items() if k != "paragraphs"}
    print(json.dumps(summary, indent=2))
    return 0


def cmd_blind(args) -> int:
    from .bench import make_blind_test

    out = make_blind_test(Path(args.bench_dir), Path(args.out or Path(args.bench_dir) / "blind"), args.seed)
    print(f"blind test ready in {out}: listen to clip_*.wav and fill scoring_sheet.csv")
    return 0


def cmd_score(args) -> int:
    from .bench import score_blind_test

    for row in score_blind_test(Path(args.blind_dir)):
        print(json.dumps(row))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="monologos", description="Endless context-driven monologues -> WAV for your DAW.")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, llm=False, tts=False):
        sp.add_argument("context", help="story context YAML")
        sp.add_argument("--out", help="output directory (default: out/<title-slug>)")
        if llm:
            sp.add_argument("--llm-provider", help="override llm.provider (ollama | openai_compat | fake)")
            sp.add_argument("--llm-model", help="override llm.model")
            sp.add_argument("--segments", type=int, help="stop after N new segments")
            sp.add_argument("--minutes", type=float, help="override total_minutes (0 = endless)")
        if tts:
            sp.add_argument("--tts", help="override tts.backend (bark | chatterbox | orpheus | kokoro | dummy)")
            sp.add_argument("--opt", action="append", metavar="KEY=VALUE", help="TTS option (repeatable)")
            sp.add_argument("--retries", type=int, default=2, help="extra attempts for chunks that fail QA")
            sp.add_argument("--qa-whisper", metavar="MODEL", help="check chunks with faster-whisper (e.g. base.en)")
            sp.add_argument("--no-full-take", action="store_true", help="skip writing full_take.wav")
            sp.add_argument("--seed", type=int, help="override the context seed (another take of the same text)")
        sp.add_argument("--max-hours", type=float, help="stop cleanly after this many hours (e.g. 11 on Kaggle)")

    sp = sub.add_parser("script", help="write the script")
    common(sp, llm=True)
    sp.set_defaults(func=cmd_script)

    sp = sub.add_parser("render", help="voice the script")
    common(sp, tts=True)
    sp.add_argument("--from", dest="from_seg", type=int)
    sp.add_argument("--to", dest="to_seg", type=int)
    sp.add_argument("--force", action="store_true", help="re-render segments even if up to date")
    sp.set_defaults(func=cmd_render)

    sp = sub.add_parser("run", help="write and voice, segment by segment")
    common(sp, llm=True, tts=True)
    sp.add_argument("--export-every", type=int, default=5, help="refresh markers every N segments")
    sp.set_defaults(func=cmd_run)

    sp = sub.add_parser("export", help="rebuild full take, markers and subtitles")
    sp.add_argument("context")
    sp.add_argument("--out")
    sp.add_argument("--tts")
    sp.add_argument("--opt", action="append")
    sp.add_argument("--no-full-take", action="store_true")
    sp.set_defaults(func=cmd_export)

    sp = sub.add_parser("voices", help="audition voices with one line")
    sp.add_argument("context")
    sp.add_argument("--out")
    sp.add_argument("--tts")
    sp.add_argument("--opt", action="append")
    sp.add_argument("--voices", nargs="+")
    sp.add_argument("--text", default="I have kept this light burning for forty years... and tonight, the sea is calling my name.")
    sp.add_argument("--emotion", default="melancholy")
    sp.add_argument("--intensity", type=float, default=0.6)
    sp.set_defaults(func=cmd_voices)

    sp = sub.add_parser("bench", help="Phase 0: voice emotional test paragraphs and record metrics")
    sp.add_argument("context")
    sp.add_argument("--out")
    sp.add_argument("--tts")
    sp.add_argument("--opt", action="append")
    sp.add_argument("--label", help="folder name for this run (default: backend name)")
    sp.add_argument("--script", help="use paragraphs from a script.jsonl instead of the built-in set")
    sp.add_argument("--limit", type=int)
    sp.set_defaults(func=cmd_bench)

    sp = sub.add_parser("blind", help="build a blind listening test from bench folders")
    sp.add_argument("bench_dir")
    sp.add_argument("--out")
    sp.add_argument("--seed", type=int)
    sp.set_defaults(func=cmd_blind)

    sp = sub.add_parser("score", help="average the filled scoring sheet per backend")
    sp.add_argument("blind_dir")
    sp.set_defaults(func=cmd_score)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
