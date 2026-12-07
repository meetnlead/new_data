"""Build the Kaggle notebook that voices ONE short chronicle (clip) of a session, in two takes.

    python tools/kaggle_clip.py --clips examples/vesper/s01/clips.jsonl --n 1 > body.json
    # then POST body.json to https://www.kaggle.com/api/v1/kernels/push (Kaggle API token)

The clip's text is embedded in the notebook, so a new clip needs no git push to be voiced; the repository is
cloned only for the code. Bark downloads once, then each T4 voices the same text with a different seed
(takes "a" and "b"), and both land in /kaggle/working as 48 kHz / 24-bit WAV plus an MP3 preview.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kaggle_audio import REPO, SETUP, code, md  # noqa: E402


def load_clip(path: Path, n: int) -> dict:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            clip = json.loads(line)
            if clip["index"] == n:
                return clip
    raise SystemExit(f"clip {n} not found in {path}")


def clip_name(prefix: str, clip: dict) -> str:
    met = "".join(ch for ch in clip.get("met", "") if ch.isalnum())
    return f"{prefix}_c{clip['index']:02d}" + (f"_{met}" if met else "")


RENDER = r'''
t = time.time()
run(f"{sys.executable} -c \"import os; os.environ['TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD']='1'; "
    "from bark.generation import preload_models; "
    "preload_models(text_use_small=False, coarse_use_small=True, fine_use_small=True)\"", log="bark_download.log")
print(f"bark downloaded in {time.time()-t:.0f}s")
segment = {k: v for k, v in CLIP.items() if k != "tts"}
opts = " ".join(f"--opt {k}={v}" for k, v in CLIP.get("tts", {}).items())
t = time.time()
procs = {}
for i, (take, seed) in enumerate(TAKES.items()):
    d = OUT / take
    d.mkdir(parents=True, exist_ok=True)
    (d / "script.jsonl").write_text(json.dumps(segment) + "\n")
    gpu = i % max(1, gpus)
    cmd = (f"{sys.executable} -m monologos.cli -v render {CTX} --out {d} --no-full-take --seed {seed} "
           f"--retries 2 {opts}")
    procs[take] = subprocess.Popen(cmd, shell=True, stdout=open(LOGS / f"render_{take}.log", "w"),
                                   stderr=subprocess.STDOUT, env={**os.environ, "CUDA_VISIBLE_DEVICES": str(gpu)})
    if gpus < 2:
        procs[take].wait()
codes = {take: p.wait() for take, p in procs.items()}
RENDER_S = time.time() - t
print("render exit codes", codes, f"in {RENDER_S:.0f}s")
summary = {"clip": CLIP["index"], "name": NAME, "render_wall_s": round(RENDER_S), "takes": {}}
for take in TAKES:
    txt = (LOGS / f"render_{take}.log").read_text()
    print(f"===== take {take}\n" + "\n".join(l for l in txt.splitlines() if "it/s]" not in l and "%|" not in l)[-1500:])
    wav = OUT / take / "segments" / f"{CLIP['index']:04d}.wav"
    meta = OUT / take / "segments" / f"{CLIP['index']:04d}.json"
    if not wav.exists():
        summary["takes"][take] = {"error": "no audio"}
        continue
    dest = WORK / f"{NAME}_{take}.wav"
    shutil.copy(wav, dest)
    run(f"ffmpeg -y -loglevel error -i {dest} -codec:a libmp3lame -b:a 192k {WORK}/{NAME}_{take}.mp3", check=False)
    m = json.loads(meta.read_text())
    chunks = [c for p in m["paragraphs"] for c in p["chunks"]]
    summary["takes"][take] = {"seed": TAKES[take], "duration_s": m["duration_s"], "chunks": len(chunks),
                              "chunks_failed_qa": sum(not c.get("qa_ok", True) for c in chunks),
                              "retries": sum(c.get("attempt", 0) for c in chunks)}
    (WORK / f"{NAME}_{take}.json").write_text(json.dumps(m, indent=2))
shutil.rmtree(OUT, ignore_errors=True)  # chunk cache and copies: everything useful is already in WORK
summary["wall_minutes"] = round((time.time() - T0) / 60, 1)
(WORK / "summary.json").write_text(json.dumps(summary, indent=2))
print(json.dumps(summary, indent=2))
'''


def build(clip: dict, name: str, branch: str, context: str, seeds: list[int]) -> dict:
    takes = {chr(ord("a") + i): s for i, s in enumerate(seeds)}
    cfg = f'''
CLIP = json.loads({json.dumps(json.dumps(clip, ensure_ascii=False))})
NAME = "{name}"
TAKES = {takes!r}
BRANCH = "{branch}"
REPO = "{REPO}"
CONTEXT = "{context}"
'''
    setup = SETUP.replace('OUT = WORK / f"audio{AUDIO:02d}"', 'OUT = WORK / "_clip"')
    cells = [md(f"# monologos · crónica {clip['index']:02d}: {clip.get('title', '')} ({len(takes)} tomas, Bark)"),
             code("import json\n" + cfg), code(setup), code(RENDER)]
    for c in cells:
        if c["cell_type"] == "code":
            ast.parse(c["source"])
    return {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python",
                                                        "name": "python3"}, "language_info": {"name": "python"}},
            "nbformat": 4, "nbformat_minor": 5}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", default="examples/vesper/s01/clips.jsonl")
    ap.add_argument("--n", type=int, required=True, help="clip index")
    ap.add_argument("--prefix", default="vesper_s01")
    ap.add_argument("--seeds", type=int, nargs="+", help="one take per seed (default: two, from the clip index)")
    ap.add_argument("--branch", default="claude/confident-carson-nc0rfw")
    ap.add_argument("--context", default="examples/vesper/vesper.yaml")
    ap.add_argument("--user", default="b1lerfile")
    ap.add_argument("--slug", default="vesper-cronica")
    ap.add_argument("--machine", default="NvidiaTeslaP100")  # see kaggle_audio.py: served at once with 2 x T4
    args = ap.parse_args()
    clip = load_clip(Path(args.clips), args.n)
    seeds = args.seeds or [2026 + 100 * args.n, 2026 + 100 * args.n + 1]
    nb = build(clip, clip_name(args.prefix, clip), args.branch, args.context, seeds)
    body = {"slug": f"{args.user}/{args.slug}", "newTitle": args.slug, "text": json.dumps(nb), "language": "python",
            "kernelType": "notebook", "isPrivate": True, "enableGpu": True, "enableTpu": False,
            "enableInternet": True, "machineShape": args.machine, "datasetDataSources": [],
            "competitionDataSources": [], "kernelDataSources": [], "modelDataSources": [], "categoryIds": []}
    print(json.dumps(body))


if __name__ == "__main__":
    main()
