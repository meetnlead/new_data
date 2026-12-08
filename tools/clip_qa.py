"""Score the takes of one chronicle: WER (faster-whisper), duration, long internal silences, clipping.

    python tools/clip_qa.py <run_dir_with_takes> examples/vesper/s01/clips.jsonl <n>

Needs faster-whisper and num2words (not runtime dependencies of monologos)."""
import json, sys
from pathlib import Path
import re
import numpy as np, soundfile as sf
from num2words import num2words
from faster_whisper import WhisperModel
from monologos.render.audio import resample
from monologos.render.qa import word_error_rate

run, clips, n = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
clip = next(json.loads(l) for l in clips.read_text().splitlines() if l.strip() and json.loads(l)["index"] == n)
ref = " ".join(p["text"] for p in clip["paragraphs"])
words = len(ref.split())
FILLERS = r"\b(uh|um|uhm|umm|hmm|mm|er|erm|ah|eh)\b[,.]?"

def spell(text):
    """Whisper writes digits; the script spells numbers out. Compare like with like."""
    text = re.sub(FILLERS, " ", text, flags=re.I)
    return re.sub(r"\d+", lambda m: " " + num2words(int(m.group())).replace("-", " ") + " ", text).replace("-", " ")

PROMPT = "Dorita. Vesper. Meridian. Tessera. Daedalus."
model = WhisperModel("small.en", device="cpu", compute_type="int8")
res = {}
for wav in sorted(run.glob("*_[ab].wav")):
    a, sr = sf.read(wav, dtype="float32")
    a = a if a.ndim == 1 else a.mean(1)
    dur = a.size / sr
    win = int(0.05 * sr)
    rms = np.sqrt(np.mean(a[: a.size // win * win].reshape(-1, win) ** 2, axis=1))
    quiet = rms < 10 ** (-45 / 20)
    longest, cur = 0, 0
    voiced = np.where(~quiet)[0]
    inner = quiet[voiced[0]:voiced[-1]] if voiced.size else quiet
    for q in inner:
        cur = cur + 1 if q else 0
        longest = max(longest, cur)
    segs, _ = model.transcribe(resample(a, sr, 16000), language="en", beam_size=5, initial_prompt=PROMPT)
    hyp = " ".join(s.text.strip() for s in segs)
    wer = word_error_rate(spell(ref), spell(hyp))
    wpm = words / dur * 60
    ok = wer <= 0.08 and 95 <= wpm <= 175 and longest * 0.05 <= 2.5 and np.max(np.abs(a)) < 0.999
    res[wav.name] = {"ok": bool(ok), "wer": round(wer, 3), "duration_s": round(dur, 1), "wpm": round(wpm),
                     "longest_pause_s": round(longest * 0.05, 2), "peak": round(float(np.max(np.abs(a))), 3),
                     "transcript": hyp}
print(json.dumps(res, indent=2, ensure_ascii=False))
