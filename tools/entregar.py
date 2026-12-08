"""Deliver approved Vesper clips to the user's PC through the orphan git branch `audio-entregas`.

    python tools/entregar.py 32            # deliver clip 32 (or a range: 1-32, or several: 30 31 32)
    python tools/entregar.py --emitir      # the PC starts playing pending clips into Ableton
    python tools/entregar.py --detener     # the PC stops before the next clip (nothing plays until --emitir)
    python tools/entregar.py --purge       # list what the stop would delete
    python tools/entregar.py --purge --si  # stop: delete the remote branch, the worktree and the WAVs in out/

The branch holds only audio and the PC-side scripts:

    vesper_s01/<clip>.wav, vesper_s01/manifest.json    the approved takes and what linea.py needs to record them
    emision.json                                      {"emitir": true|false}: the PC plays only while it is true
    linea.py, actualizar.bat, VesperLinea/            copied from tools/ableton on every delivery (self-updating)

Audio never enters the working branch, so deleting `audio-entregas` at the stop leaves no audio in the cloud.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from monologos.script.models import Segment, read_script  # noqa: E402

BRANCH = "audio-entregas"
SERIES = "vesper_s01"
WORKTREE = ROOT / ".audio-entregas"
PC_FILES = ("linea.py", "actualizar.bat", "VesperLinea/__init__.py")


def clip_file(prefix: str, seg: Segment) -> str:
    """Same name as tools/clip_worker.py gives the clip (kept in step by tests/test_entregar.py)."""
    met = "".join(c for c in seg.met if c.isalnum())
    return f"{prefix}_{seg.index:03d}" + (f"_{met}" if met else "") + (f"_{seg.speaker}" if seg.speaker else "") + ".wav"


def met_minutes(met: str) -> int:
    hours, minutes = met.split(":")
    return int(hours) * 60 + int(minutes)


def read_outline(path: Path) -> list[tuple[int, str, str]]:
    """(item, met, type) for every numbered row of the escaleta table."""
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\|\s*(\d+)\s*\|\s*(\d+:\d\d)\s*\|\s*([^|]+?)\s*\|", line)
        if m:
            rows.append((int(m.group(1)), m.group(2), m.group(3)))
    return rows


def outline_item(outline: list[tuple[int, str, str]], met: str) -> tuple[int, str, str]:
    """The last outline row that starts at or before this mission time."""
    best = outline[0]
    for row in outline:
        if met_minutes(row[1]) <= met_minutes(met):
            best = row
    return best


def manifest_entry(seg: Segment, wav: Path, outline) -> dict:
    item, met, kind = outline_item(outline, seg.met)
    return {"clip": seg.index, "file": wav.name, "speaker": seg.speaker or "daniel", "met": seg.met,
            "item": item, "item_label": f"{item} · {met} {kind}", "duration_s": round(sf.info(str(wav)).duration, 3),
            "version": hashlib.sha1(wav.read_bytes()).hexdigest()[:12]}


def update_manifest(manifest: dict, entries: list[dict]) -> dict:
    clips = {c["clip"]: c for c in manifest.get("clips", [])}
    clips.update({e["clip"]: e for e in entries})
    return {"serie": SERIES, "clips": [clips[k] for k in sorted(clips)]}


def parse_clips(values: list[str]) -> list[int]:
    out: list[int] = []
    for v in values:
        a, _, b = v.partition("-")
        out.extend(range(int(a), int(b or a) + 1))
    return sorted(set(out))


# ---------------------------------------------------------------------------------------------------- git
def git(*args: str, cwd: Path = ROOT, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, check=check, text=True, capture_output=True)


def remote_has_branch() -> bool:
    return bool(git("ls-remote", "--heads", "origin", BRANCH).stdout.strip())


def ensure_worktree() -> Path:
    if (WORKTREE / ".git").exists():
        if remote_has_branch():
            git("pull", "--ff-only", "origin", BRANCH, cwd=WORKTREE)
        return WORKTREE
    git("worktree", "prune")
    if remote_has_branch():
        git("fetch", "origin", f"{BRANCH}:{BRANCH}", check=False)
        git("worktree", "add", str(WORKTREE), BRANCH)
    else:
        git("worktree", "add", "--orphan", "-b", BRANCH, str(WORKTREE))
    return WORKTREE


def push(tree: Path, message: str) -> bool:
    git("add", "-A", "-f", ".", cwd=tree)
    if not git("status", "--porcelain", cwd=tree).stdout.strip():
        return False
    trailer = ("\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n"
               "Claude-Session: https://claude.ai/code/session_01GiMKym4phjvptovRMzVuD5")
    git("commit", "-q", "-m", message + trailer, cwd=tree)
    for attempt in range(4):
        if git("push", "-q", "-u", "origin", BRANCH, cwd=tree, check=False).returncode == 0:
            return True
    raise RuntimeError(f"could not push {BRANCH}")


# ---------------------------------------------------------------------------------------------------- commands
def deliver(numbers: list[int], clips_path: Path, outline_path: Path, out_dir: Path, prefix: str,
            tree: Path | None = None) -> list[dict]:
    segments = {s.index: s for s in read_script(clips_path)}
    outline = read_outline(outline_path)
    tree = tree or ensure_worktree()
    dest = tree / SERIES
    dest.mkdir(parents=True, exist_ok=True)
    entries = []
    for n in numbers:
        if n not in segments:
            raise SystemExit(f"clip {n} is not in {clips_path}")
        src = out_dir / clip_file(prefix, segments[n])
        if not src.exists():
            raise SystemExit(f"missing {src}: render the clip first")
        shutil.copy2(src, dest / src.name)
        entries.append(manifest_entry(segments[n], dest / src.name, outline))
    manifest_path = dest / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    manifest_path.write_text(json.dumps(update_manifest(manifest, entries), ensure_ascii=False, indent=1) + "\n",
                             encoding="utf-8")
    for rel in PC_FILES:
        target = tree / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "tools" / "ableton" / rel, target)
    return entries


def set_emission(on: bool, tree: Path | None = None) -> Path:
    tree = tree or ensure_worktree()
    path = tree / "emision.json"
    path.write_text(json.dumps({"emitir": on}) + "\n", encoding="utf-8")
    return path


def purge(out_dirs: list[Path], really: bool) -> list[str]:
    actions = []
    if remote_has_branch():
        actions.append(f"borrar la rama remota origin/{BRANCH}")
    if WORKTREE.exists():
        actions.append(f"borrar el worktree {WORKTREE.name} y la rama local {BRANCH}")
    wavs = [w for d in out_dirs if d.exists() for w in d.rglob("*.wav")]
    if wavs:
        actions.append(f"borrar {len(wavs)} WAV en {', '.join(str(d.relative_to(ROOT)) for d in out_dirs)}")
    if not really:
        return actions
    if remote_has_branch():
        git("push", "origin", "--delete", BRANCH)
    if WORKTREE.exists():
        git("worktree", "remove", "--force", str(WORKTREE))
    git("branch", "-D", BRANCH, check=False)
    for w in wavs:
        w.unlink()
    return actions


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("clips", nargs="*", help="clip numbers or ranges (1-32)")
    ap.add_argument("--clips-file", type=Path, default=ROOT / "examples/vesper/s01/clips.jsonl")
    ap.add_argument("--escaleta", type=Path, default=ROOT / "examples/vesper/s01/escaleta.md")
    ap.add_argument("--out", type=Path, default=ROOT / "out" / SERIES)
    ap.add_argument("--prefix", default=SERIES)
    switch = ap.add_mutually_exclusive_group()
    switch.add_argument("--emitir", action="store_true", help="let the PC play pending clips into Ableton")
    switch.add_argument("--detener", action="store_true", help="stop the PC before its next clip")
    ap.add_argument("--purge", action="store_true", help="stop: delete all delivered and rendered audio")
    ap.add_argument("--si", action="store_true", help="with --purge: really delete (otherwise only list)")
    args = ap.parse_args(argv)
    if args.purge:
        actions = purge(sorted(ROOT.joinpath("out").glob(f"{SERIES}*")), args.si)
        print(("Hecho:" if args.si else "El stop haría esto (agrega --si para ejecutarlo):"))
        for a in actions or ["nada que borrar"]:
            print(" -", a)
        return 0
    if args.emitir or args.detener:
        set_emission(args.emitir)
        pushed = push(WORKTREE, "Emisión " + ("activada" if args.emitir else "detenida"))
        print(("emisión ACTIVADA" if args.emitir else "emisión DETENIDA") + ("" if pushed else " (ya estaba así)"))
        if not args.clips:
            return 0
    if not args.clips:
        ap.error("give clip numbers, --emitir/--detener, or --purge")
    numbers = parse_clips(args.clips)
    entries = deliver(numbers, args.clips_file, args.escaleta, args.out, args.prefix)
    label = f"{numbers[0]:03d}" if len(numbers) == 1 else f"{numbers[0]:03d}-{numbers[-1]:03d}"
    pushed = push(WORKTREE, f"Entrega {label}")
    for e in entries:
        print(f"clip {e['clip']:3d}  {e['file']}  {e['duration_s']:5.1f} s  ítem {e['item_label']}")
    print(f"{'subido a' if pushed else 'sin cambios en'} origin/{BRANCH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
