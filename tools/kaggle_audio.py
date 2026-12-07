"""Build the Kaggle notebook that writes and voices one planned audio of an episode, end to end.

    python tools/kaggle_audio.py --audio 1 > body.json
    # then POST body.json to https://www.kaggle.com/api/v1/kernels/push (Kaggle API token)

The notebook: clones this repository, installs Bark on Kaggle's own CUDA torch, starts Ollama on GPU 0 and
writes the audio's segments while GPU 1 downloads Bark, then voices half of the segments on each T4 and exports
audios/audio_NN.wav (+ .srt, markers.csv, cues.csv) and an MP3 preview to /kaggle/working.
"""

from __future__ import annotations

import argparse
import ast
import json

REPO = "https://github.com/meetnlead/new_data.git"


def md(text: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": text}


def code(text: str) -> dict:
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": text}


SETUP = r'''
import json, os, shutil, subprocess, sys, time
from pathlib import Path
T0 = time.time()
WORK = Path("/kaggle/working") if Path("/kaggle/working").exists() else Path("/tmp/working")
OUT = WORK / f"audio{AUDIO:02d}"
LOGS = WORK / "logs"
for d in (OUT, LOGS):
    d.mkdir(parents=True, exist_ok=True)

def run(cmd, env=None, log=None, check=True):
    print(f"[{time.time()-T0:6.0f}s] $ {cmd}", flush=True)
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, env={**os.environ, **(env or {})})
    text = r.stdout + r.stderr
    if log:
        (LOGS / log).write_text(text)
    print("\n".join(l for l in text.splitlines() if "it/s]" not in l)[-3000:], flush=True)
    if check and r.returncode:
        raise RuntimeError(f"command failed ({r.returncode}): {cmd}")
    return text

gpus = run("nvidia-smi -L", check=False).count("GPU ")
if gpus == 0:
    raise RuntimeError("No GPU: enable Accelerator = GPU T4 x2 and Internet in the notebook settings.")
run(f"git clone -q --depth 1 -b {BRANCH} {REPO} /tmp/monologos")
run("git -C /tmp/monologos log --oneline -1")
# Kaggle's preinstalled CUDA torch is reused: Bark and monologos are pure Python on top of it.
run("pip install -q --no-deps 'suno-bark @ git+https://github.com/suno-ai/bark.git' encodec funcy einops pyloudnorm")
run("pip install -q --no-deps -e /tmp/monologos")
run(f"{sys.executable} -c 'import torch, monologos, bark; print(torch.__version__, torch.cuda.device_count())'")
CTX = f"/tmp/monologos/{CONTEXT}"
print(f"setup done in {time.time()-T0:.0f}s, {gpus} GPU(s)")
'''

BARK_WARMUP = r'''
# GPU 1 (or 0) downloads and warms up the Bark checkpoints while the script is being written.
warm = subprocess.Popen(
    [sys.executable, "-c", "import os; os.environ['TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD']='1'; "
     "from bark.generation import preload_models; "
     "preload_models(text_use_small=False, coarse_use_small=True, fine_use_small=True); print('bark ready')"],
    stdout=open(LOGS / "bark_warmup.log", "w"), stderr=subprocess.STDOUT,
    env={**os.environ, "CUDA_VISIBLE_DEVICES": "1" if gpus > 1 else "0"})
'''

OLLAMA = r'''
if shutil.which("ollama") is None:
    run("apt-get install -y -qq zstd > /dev/null 2>&1 || true", check=False)
    run("curl -fsSL https://ollama.com/install.sh | sh", log="ollama_install.log")
ollama = subprocess.Popen(["ollama", "serve"], stdout=open(LOGS / "ollama.log", "w"), stderr=subprocess.STDOUT,
                          env={**os.environ, "CUDA_VISIBLE_DEVICES": "0", "OLLAMA_KEEP_ALIVE": "24h"})
import urllib.request
for _ in range(60):
    try:
        urllib.request.urlopen("http://localhost:11434/api/tags", timeout=2)
        break
    except Exception:
        time.sleep(2)
else:
    raise RuntimeError("Ollama did not start; see logs/ollama.log")
run(f"ollama pull {LLM_MODEL}", log="ollama_pull.log")
'''

SCRIPT = r'''
t = time.time()
run(f"{sys.executable} -m monologos.cli -v script {CTX} --out {OUT} --llm-model {LLM_MODEL} --segments {SEGMENTS}",
    log="script.log")
print(f"script written in {time.time()-t:.0f}s")
ollama.terminate()  # free GPU 0 for the voice
time.sleep(5)
if "warm" in globals():
    warm.wait()
    print((LOGS / "bark_warmup.log").read_text()[-1500:])
lines = [json.loads(l) for l in (OUT / "script.jsonl").read_text().splitlines() if l.strip()]
print(f"{len(lines)} segments, {sum(len(p['text'].split()) for s in lines for p in s['paragraphs'])} words")
print((OUT / "script.md").read_text()[:3000])
(WORK / "summary.json").write_text(json.dumps({"audio": AUDIO, "segments": len(lines), "words": [
    sum(len(p["text"].split()) for p in s["paragraphs"]) for s in lines],
    "wall_minutes": round((time.time() - T0) / 60, 1)}, indent=2))
'''

RENDER = r'''
t = time.time()
idx = [s["index"] for s in lines]
lanes = [idx[: (len(idx) + 1) // 2], idx[(len(idx) + 1) // 2 :]] if gpus > 1 else [idx]
procs = []
for gpu, lane in enumerate(lanes):
    if not lane:
        continue
    cmd = (f"{sys.executable} -m monologos.cli -v render {CTX} --out {OUT} --from {lane[0]} --to {lane[-1]} "
           f"--no-full-take --max-hours {MAX_RENDER_HOURS}")
    print(f"GPU {gpu}: segments {lane[0]}-{lane[-1]}")
    procs.append(subprocess.Popen(cmd, shell=True, stdout=open(LOGS / f"render_gpu{gpu}.log", "w"),
                                  stderr=subprocess.STDOUT, env={**os.environ, "CUDA_VISIBLE_DEVICES": str(gpu)}))
codes = [p.wait() for p in procs]
RENDER_S = time.time() - t
print("render exit codes", codes, f"in {RENDER_S:.0f}s")
for gpu in range(len(procs)):
    txt = (LOGS / f"render_gpu{gpu}.log").read_text()
    print(f"===== GPU {gpu}\n" + "\n".join(l for l in txt.splitlines() if "it/s]" not in l and "%|" not in l)[-2500:])
'''

FINISH = r'''
run(f"{sys.executable} -m monologos.cli export {CTX} --out {OUT}", log="export.log")
manifest = json.loads((OUT / "manifest.json").read_text())
print(json.dumps(manifest, indent=2))
take = OUT / "audios" / f"audio_{AUDIO:02d}.wav"
if take.exists():
    run(f"ffmpeg -y -loglevel error -i {take} -codec:a libmp3lame -b:a 160k {WORK}/audio_{AUDIO:02d}_preview.mp3",
        check=False)
shutil.rmtree(OUT / "chunks", ignore_errors=True)  # raw TTS cache: large and not needed in the output
for d in ("segments",):
    for f in (OUT / d).glob("*.wav"):
        f.unlink()  # the take holds the same audio; keep the per-segment JSON metadata
seg_meta = [json.loads(p.read_text()) for p in sorted((OUT / "segments").glob("*.json"))]
qa = [c for m in seg_meta for p in m["paragraphs"] for c in p["chunks"] if not c.get("qa_ok", True)]
summary = {"audio": AUDIO, "segments": len(seg_meta), "total": manifest.get("total"),
           "audio_s": manifest.get("total_s"), "render_wall_s": round(RENDER_S),
           "gpu_s_per_audio_s": round(RENDER_S * len(procs) / max(1, manifest.get("total_s") or 1), 2),
           "chunks_failed_qa": len(qa),
           "wall_minutes": round((time.time() - T0) / 60, 1)}
(WORK / "summary.json").write_text(json.dumps(summary, indent=2))
print(json.dumps(summary, indent=2))
'''


def build(audio: int, branch: str, context: str, model: str, segments: int | None, script_only: bool = False) -> dict:
    cfg = f'''
AUDIO = {audio}
BRANCH = "{branch}"
REPO = "{REPO}"
CONTEXT = "{context}"
LLM_MODEL = "{model}"
SEGMENTS = {segments if segments else 12}  # one 30-minute audio = 12 segments of ~350 words
MAX_RENDER_HOURS = 6
'''
    if script_only:  # cheap iteration on the writing: ~15 GPU minutes, no voice
        cells = [md(f"# monologos · guion del audio {audio:02d} (solo texto, Ollama)"),
                 code(cfg), code(SETUP), code(OLLAMA), code(SCRIPT)]
    else:
        cells = [md(f"# monologos · audio {audio:02d} de punta a punta (guion con Ollama + voz con Bark, 2 × T4)"),
                 code(cfg), code(SETUP), code(BARK_WARMUP), code(OLLAMA), code(SCRIPT), code(RENDER), code(FINISH)]
    for c in cells:
        if c["cell_type"] == "code":
            ast.parse(c["source"])
    nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python",
                                                      "name": "python3"}, "language_info": {"name": "python"}},
          "nbformat": 4, "nbformat_minor": 5}
    return nb


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", type=int, default=1)
    ap.add_argument("--branch", default="claude/confident-carson-nc0rfw")
    ap.add_argument("--context", default="examples/vesper/vesper.yaml")
    ap.add_argument("--model", default="qwen2.5:7b-instruct")
    ap.add_argument("--segments", type=int)
    ap.add_argument("--user", default="b1lerfile")
    ap.add_argument("--slug", default="monologos-audio")
    ap.add_argument("--script-only", action="store_true", help="write the script without voicing it")
    # December 2026: runs pushed with machineShape "NvidiaTeslaT4" sat in a queue that never moved, while
    # "NvidiaTeslaP100" was assigned two T4s at once. Kaggle maps the name to whatever GPU pool it serves.
    ap.add_argument("--machine", default="NvidiaTeslaP100")
    args = ap.parse_args()
    nb = build(args.audio, args.branch, args.context, args.model, args.segments, args.script_only)
    body = {"slug": f"{args.user}/{args.slug}", "newTitle": args.slug, "text": json.dumps(nb), "language": "python",
            "kernelType": "notebook", "isPrivate": True, "enableGpu": True, "enableTpu": False,
            "enableInternet": True, "machineShape": args.machine, "datasetDataSources": [],
            "competitionDataSources": [], "kernelDataSources": [], "modelDataSources": [], "categoryIds": []}
    print(json.dumps(body))


if __name__ == "__main__":
    main()
