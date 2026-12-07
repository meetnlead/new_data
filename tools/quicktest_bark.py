"""Build + push a short Kaggle notebook that times Bark configurations on 3 x ~20 s samples."""

import json
import sys

ITER = sys.argv[1] if len(sys.argv) > 1 else "1"

SAMPLES = [
    ("melancholy", 0.6, "Every night I climb the same one hundred and twelve steps. I used to count them out loud, the way my "
     "father did. Now I count them in silence... and the silence counts back. Forty years of nights, and the lamp has "
     "never gone out. Not once. Not even the night the Halcyon went down."),
    ("fear", 0.8, "There. Did you hear it? Three knocks on the iron door. Nobody has rowed out here in weeks, not since "
     "the storm began. I am not going to open it. I am not going to open it... Maria, if that is you, I am sorry. I kept "
     "the light burning, I swear I did."),
    ("tender", 0.4, "Maria used to hum while she mended the nets. A little tune with no name. I can still hear it when "
     "the wind drops, and for a moment the tower feels like a house again. Tonight I will write to our daughter. I will "
     "tell her the sea is calm, even if it is not."),
]

COMMON = r'''
import json, os, re, sys, time
import numpy as np
SAMPLES = json.loads(os.environ["QT_SAMPLES"])
VOICE = os.environ.get("QT_VOICE", "v2/en_speaker_6")
OUT = os.environ["QT_OUT"]
PAUSE = 0.30

def chunks(text, max_chars=200, max_sent=2):
    sents = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]
    out, cur = [], []
    for s in sents:
        if cur and (len(cur) >= max_sent or len(" ".join(cur + [s])) > max_chars):
            out.append(" ".join(cur)); cur = [s]
        else:
            cur.append(s)
    if cur:
        out.append(" ".join(cur))
    return out

def trim(a, sr, thr=0.01):
    idx = np.where(np.abs(a) > thr)[0]
    if idx.size == 0:
        return a
    pad = int(0.05 * sr)
    return a[max(0, idx[0] - pad): idx[-1] + pad]

def save(name, pieces, sr, timing):
    import soundfile as sf
    os.makedirs(f"{OUT}/{name}", exist_ok=True)
    gap = np.zeros(int(PAUSE * sr), dtype=np.float32)
    for i, parts in enumerate(pieces, 1):
        joined = []
        for j, p in enumerate(parts):
            if j:
                joined.append(gap)
            joined.append(trim(np.asarray(p, dtype=np.float32), sr))
        audio = np.concatenate(joined)
        peak = float(np.max(np.abs(audio))) or 1.0
        sf.write(f"{OUT}/{name}/sample{i}_{SAMPLES[i-1][0]}.wav", audio / peak * 0.89, sr, subtype="PCM_24")
    json.dump(timing, open(f"{OUT}/{name}/timing.json", "w"), indent=2)
    print(name, json.dumps(timing))
'''

ORIG = COMMON + r'''
os.environ["TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD"] = "1"
import torch
from bark.generation import (SAMPLE_RATE, codec_decode, generate_coarse, generate_fine,
                             generate_text_semantic, preload_models)
mode = sys.argv[1]
small = mode != "orig-full"
t0 = time.time()
preload_models(text_use_small=False, coarse_use_small=small, fine_use_small=small)
load_s = time.time() - t0
TT = float(sys.argv[2]) if len(sys.argv) > 2 else float(os.environ.get("QT_TEXT_TEMP", 0.7))
CT, FT = float(os.environ.get("QT_COARSE_TEMP", 0.7)), 0.5
NAME = f"{mode}-t{TT}"

def synth(text, seed):
    torch.manual_seed(seed); np.random.seed(seed)
    words = len(text.split())
    cap = None if mode == "orig-full" else words / 2.2 * 1.6 + 1.5  # stop runaway generations
    sem = generate_text_semantic(text, history_prompt=VOICE, temp=TT, silent=True, use_kv_caching=True,
                                 max_gen_duration_s=cap)
    coarse = generate_coarse(sem, history_prompt=VOICE, temp=CT, silent=True, use_kv_caching=True)
    fine = generate_fine(coarse, history_prompt=VOICE, temp=FT)
    return codec_decode(fine)

synth("Warm up.", 0)
torch.cuda.synchronize(); torch.cuda.reset_peak_memory_stats()
which = SAMPLES[:1] if mode == "orig-full" else SAMPLES
pieces, t0 = [], time.time()
for k, (_, _, text) in enumerate(which):
    pieces.append([synth(c, 1000 + 10 * k + j) for j, c in enumerate(chunks(text))])
synth_s = time.time() - t0
audio_s = sum(sum(len(p) for p in ps) for ps in pieces) / SAMPLE_RATE
save(NAME, pieces, SAMPLE_RATE, {"mode": NAME, "load_s": round(load_s, 1), "synth_s": round(synth_s, 1),
     "audio_s": round(audio_s, 1), "rtf": round(synth_s / audio_s, 3), "text_temp": TT, "coarse_temp": CT,
     "gpu_peak_gb": round(torch.cuda.max_memory_allocated() / 1e9, 2)})
'''

HF = COMMON + r'''
import torch
from transformers import AutoProcessor, BarkModel
mode = sys.argv[1]
repo = "suno/bark" if mode == "hf-full" else "suno/bark-small"
t0 = time.time()
processor = AutoProcessor.from_pretrained(repo)
model = BarkModel.from_pretrained(repo, torch_dtype=torch.float16).to("cuda").eval()
load_s = time.time() - t0
SR = model.generation_config.sample_rate
TT = float(sys.argv[2]) if len(sys.argv) > 2 else float(os.environ.get("QT_TEXT_TEMP", 0.7))
CT = float(os.environ.get("QT_COARSE_TEMP", 0.7))
NAME = f"{mode}-t{TT}"
gen_kw = dict(do_sample=True, semantic_temperature=TT, coarse_temperature=CT, fine_temperature=0.5)

def run(texts):
    inputs = processor(texts, voice_preset=VOICE, return_tensors="pt").to("cuda")
    with torch.inference_mode():
        try:
            audio, lengths = model.generate(**inputs, **gen_kw, return_output_lengths=True)
            lengths = lengths.tolist() if hasattr(lengths, "tolist") else [int(x) for x in lengths]
        except TypeError:
            audio = model.generate(**inputs, **gen_kw); lengths = [audio.shape[-1]] * audio.shape[0]
    audio = audio.float().cpu().numpy()
    return [audio[i, : lengths[i]] for i in range(audio.shape[0])]

run(["Warm up."])
torch.cuda.synchronize(); torch.cuda.reset_peak_memory_stats()
all_chunks = [(k, c) for k, (_, _, t) in enumerate(SAMPLES) for c in chunks(t)]
torch.manual_seed(1000)
t0 = time.time()
outs = run([c for _, c in all_chunks])  # one batch with every chunk of the 3 samples
synth_s = time.time() - t0
pieces = [[] for _ in SAMPLES]
for (k, _), a in zip(all_chunks, outs):
    pieces[k].append(a)
audio_s = sum(len(a) for a in outs) / SR
save(NAME, pieces, SR, {"mode": NAME, "batch": len(all_chunks), "load_s": round(load_s, 1), "synth_s": round(synth_s, 1),
     "audio_s": round(audio_s, 1), "rtf": round(synth_s / audio_s, 3), "text_temp": TT, "coarse_temp": CT,
     "gpu_peak_gb": round(torch.cuda.max_memory_allocated() / 1e9, 2)})
'''


def md(s):
    return {"cell_type": "markdown", "metadata": {}, "source": s.strip().splitlines(keepends=True)}


def code(s):
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
            "source": s.strip().splitlines(keepends=True)}


setup = r'''
import json, os, subprocess, sys, time
from pathlib import Path
T0 = time.time()
OUT = "/kaggle/working/quick"
os.makedirs(OUT, exist_ok=True)
def sh(cmd):
    print("$", cmd); r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    print(r.stdout[-2000:], r.stderr[-2000:]); r.check_returncode(); return r.stdout
print(sh("nvidia-smi -L"))
# Reuse Kaggle's preinstalled CUDA torch (no 2.5 GB download per env): Bark itself is pure Python.
sh("pip install -q --no-deps 'suno-bark @ git+https://github.com/suno-ai/bark.git' encodec funcy einops")
print(sh(f"{sys.executable} -c 'import torch, torchaudio, transformers; print(torch.__version__, torchaudio.__version__, transformers.__version__, torch.cuda.is_available())'"))
ORIG_PY = sys.executable
HF_PY = sys.executable
if subprocess.run([sys.executable, "-c", "from transformers import BarkModel"]).returncode != 0:
    # transformers v5 dropped Bark: overlay v4 in a venv that still sees the system torch
    sh(f"{sys.executable} -m venv --system-site-packages /tmp/v_hf && /tmp/v_hf/bin/pip install -q 'transformers>=4.45,<5'")
    HF_PY = "/tmp/v_hf/bin/python"
print(f"envs ready in {time.time()-T0:.0f}s", ORIG_PY, HF_PY)
'''

run_cell = r'''
Path("/tmp/orig.py").write_text(ORIG_SRC)
Path("/tmp/hf.py").write_text(HF_SRC)
env = {**os.environ, "QT_SAMPLES": json.dumps(SAMPLES), "QT_OUT": OUT, "QT_VOICE": VOICE,
       "QT_TEXT_TEMP": str(TEXT_TEMP), "QT_COARSE_TEMP": str(COARSE_TEMP)}
def lane(gpu, steps, log):
    cmd = " && ".join(steps)
    return subprocess.Popen(cmd, shell=True, env={**env, "CUDA_VISIBLE_DEVICES": str(gpu)},
                            stdout=open(log, "w"), stderr=subprocess.STDOUT)
t = time.time()
# Both T4s at once: GPU0 runs original Bark, GPU1 runs the batched transformers version.
a = lane(0, [f"{ORIG_PY} /tmp/orig.py orig-mixed 0.6", f"{ORIG_PY} /tmp/orig.py orig-mixed 0.5"], f"{OUT}/lane0.log")
b = lane(1, [f"{HF_PY} /tmp/hf.py hf-full 0.7", f"{HF_PY} /tmp/hf.py hf-small 0.7"], f"{OUT}/lane1.log")
ra, rb = a.wait(), b.wait()
print("exit codes", ra, rb, f"wall {time.time()-t:.0f}s, total {time.time()-T0:.0f}s")
for log in ("lane0.log", "lane1.log"):
    txt = Path(f"{OUT}/{log}").read_text()
    print(f"===== {log}\n" + "\n".join(l for l in txt.splitlines() if "it/s]" not in l)[-4000:])
for f in sorted(Path(OUT).glob("*/timing.json")):
    print(f.parent.name, f.read_text())
'''

cfg = f'''
ITERATION = {ITER}
VOICE = "v2/en_speaker_6"
TEXT_TEMP = 0.7
COARSE_TEMP = 0.7
SAMPLES = {json.dumps(SAMPLES, ensure_ascii=False)}
ORIG_SRC = {json.dumps(ORIG)}
HF_SRC = {json.dumps(HF)}
'''

nb = {"cells": [md("# monologos · test rápido de Bark (3 muestras de ~20 s, 4 configuraciones, 2 GPUs en paralelo)"),
                code(cfg), code(setup), code(run_cell)],
      "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                   "language_info": {"name": "python"}},
      "nbformat": 4, "nbformat_minor": 5}
body = {"slug": "b1lerfile/monologos-quicktest", "newTitle": "monologos-quicktest", "text": json.dumps(nb),
        "language": "python", "kernelType": "notebook", "isPrivate": True, "enableGpu": True, "enableTpu": False,
        "enableInternet": True, "machineShape": "NvidiaTeslaT4", "datasetDataSources": [], "competitionDataSources": [],
        "kernelDataSources": [], "modelDataSources": [], "categoryIds": []}
json.dump(body, open("qt_body.json", "w"))  # push with: POST https://www.kaggle.com/api/v1/kernels/push
# local syntax check of every code cell and embedded script
import ast
for c in nb["cells"]:
    if c["cell_type"] == "code":
        ast.parse("".join(c["source"]))
ast.parse(ORIG); ast.parse(HF)
print("ok")
