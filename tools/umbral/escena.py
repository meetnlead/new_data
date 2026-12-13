"""Misión Umbral — voice transmissions with Bark (int8, KV cache) and build them as radio.

    python tools/umbral/escena.py 1 2 3          # these transmissions, one after the other
    python tools/umbral/escena.py --continuo     # live: voice every new line of clips.jsonl as it appears, deliver
                                                 # it to the PC's line at once and register it

Each spoken line of historias/umbral/clips.jsonl is its own Bark take (Víctor with his voice; the central or the
station with the voice and temperature the director chose), checked with Whisper (language from voces.yaml) (up to 2 takes, best WER
kept). Writes out/umbral/<nnn>_<fase>.wav (radio, 48 kHz / 24-bit), out/umbral/<nnn>/<k>_<quien>.wav (dry lines) and
out/umbral/<nnn>/qa.json.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "src"))
sys.path.insert(0, str(HERE.parent))

from comun import OUT, STORY, get_clip, load_config, wer  # noqa: E402
from radio import SR, montage, to_48k, treat  # noqa: E402

TAKES = 1          # live: one take per line; Whisper only measures (--tomas 2 keeps the better of two)
GOOD_WER = 0.25
BABBLE_WER = 0.6   # a take this far from the text is Bark babbling: always voiced again (at most MAX_TAKES)
MAX_TAKES = 3


def victor_temp(cfg: dict, clip_number: int) -> float:
    """Víctor's text temperature: fixed, or drawn from a [low, high] range with the clip's seed."""
    temp = cfg["victor"]["text_temp"]
    if isinstance(temp, (list, tuple)):
        rng = random.Random(int(cfg["semilla"]) * 7907 + int(clip_number))
        return round(rng.uniform(float(temp[0]), float(temp[1])), 2)
    return float(temp)


def voice_of(line: dict, clip: dict, cfg: dict) -> tuple[str, float, str]:
    """(Bark voice, text temperature, radio treatment) for one spoken line."""
    if line["quien"] == "victor":
        voice = cfg["victor"].get("ancla") or cfg["victor"]["voz"]
        if voice.endswith(".npz") and not Path(voice).is_absolute():
            voice = str(HERE.parents[1] / voice)
        return voice, victor_temp(cfg, clip["clip"]), cfg["victor"]["radio"]
    d = clip.get("director", {})
    if d.get("interlocutor") != line["quien"]:
        raise ValueError(f"clip {clip['clip']}: {line['quien']} speaks but the director chose {d.get('interlocutor')}")
    return d["voz"], float(d["text_temp"]), cfg["coros"][line["quien"]]["radio"]


class Voices:
    def __init__(self, cfg: dict):
        os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")
        import torch
        from bark.generation import preload_models
        from clip_worker import quantize_bark_int8
        from faster_whisper import WhisperModel

        torch.set_num_threads(os.cpu_count() or 4)
        started = time.time()
        preload_models(text_use_small=False, coarse_use_small=True, fine_use_small=True)
        quantize_bark_int8()
        whisper = cfg.get("whisper", {})
        self.language = whisper.get("idioma", "en")
        self.asr = WhisperModel(whisper.get("modelo", "small.en"), device="cpu", compute_type="int8")
        self.cfg, self.torch = cfg, torch
        print(f"bark y whisper listos en {time.time() - started:.0f} s", flush=True)

    def take(self, text: str, voice: str, text_temp: float, seed: int) -> np.ndarray:
        from bark.generation import codec_decode, generate_coarse, generate_fine, generate_text_semantic
        from monologos.tts.bark import max_duration_s

        self.torch.manual_seed(seed)
        np.random.seed(seed)
        sem = generate_text_semantic(text, history_prompt=voice, temp=text_temp, silent=True, use_kv_caching=True,
                                     max_gen_duration_s=max_duration_s(text))
        coarse = generate_coarse(sem, history_prompt=voice, temp=self.cfg["coarse_temp"], silent=True,
                                 use_kv_caching=True)
        fine = generate_fine(coarse, history_prompt=voice, temp=self.cfg["fine_temp"], silent=True)
        self.last_history = {"semantic_prompt": sem, "coarse_prompt": coarse, "fine_prompt": fine}
        return codec_decode(fine)

    def heard(self, audio24: np.ndarray) -> str:
        x16 = np.interp(np.arange(0, len(audio24), 1.5), np.arange(len(audio24)), audio24).astype(np.float32)
        segs, _ = self.asr.transcribe(x16, language=self.language, beam_size=3, initial_prompt=self.cfg.get("pista_whisper"))
        return " ".join(s.text.strip() for s in segs)


def render(clip: dict, voices: Voices, cfg: dict, out: Path, takes: int = TAKES) -> dict:
    folder = out / f"{clip['clip']:03d}"
    folder.mkdir(parents=True, exist_ok=True)
    qa, parts, discarded = {}, [], []
    for k, line in enumerate(clip["lineas"], 1):
        voice, temp, treatment = voice_of(line, clip, cfg)
        best = None
        for attempt in range(MAX_TAKES if cfg.get("descartar_balbuceo", True) else takes):
            if attempt >= takes and best[0] <= BABBLE_WER:
                break
            seed = int(cfg["semilla"]) * 1009 + clip["clip"] * 101 + k * 13 + 7919 * attempt
            started = time.time()
            audio = voices.take(line["texto"], voice, temp, seed)
            hyp = voices.heard(audio)
            score = wer(line["texto"], hyp)
            print(f"  {clip['clip']}.{k} {line['quien']:8s} toma {attempt + 1}: {len(audio) / 24000:4.1f} s en "
                  f"{time.time() - started:3.0f} s  WER {score:.2f}  «{hyp}»", flush=True)
            if best is None or score < best[0]:
                best = (score, audio, hyp, seed, voices.last_history)
            if score <= GOOD_WER:
                break
        score, audio, hyp, seed, history = best
        if score > BABBLE_WER and cfg.get("descartar_balbuceo", True):
            discarded.append({"linea": k, "quien": line["quien"], "wer": round(score, 2), "oido": hyp})
        audio48 = to_48k(audio, 24000)
        sf.write(folder / f"{k}_{line['quien']}.wav", audio48, SR, subtype="PCM_24")
        np.savez(folder / f"{k}_{line['quien']}.npz", **history)  # Bark history: a natural take can become an anchor
        parts.append(treat(audio48, cfg["radio"][treatment]))
        qa[str(k)] = {"quien": line["quien"], "voz": voice, "text_temp": temp, "semilla": seed, "wer": round(score, 2),
                      "oido": hyp, "dur_s": round(len(audio) / 24000, 2)}
    # A babbling interlocutor is dropped: Víctor's call stays and the silence becomes the answer.
    for bad in [d for d in discarded if d["quien"] != "victor"]:
        k = bad["linea"]
        parts[k - 1] = None
        qa[str(k)]["omitida"] = True
        discarded.remove(bad)
        print(f"clip {clip['clip']}: réplica {k} ({bad['quien']}) balbuceada, se omite", flush=True)
    parts = [p for p in parts if p is not None]
    if discarded:  # never deliver Víctor babbling: the writer rewrites this fragment with other words
        (folder / "descartado.json").write_text(json.dumps(discarded, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"clip {clip['clip']} descartado: balbuceo en {[d['linea'] for d in discarded]}", flush=True)
        return {"descartado": discarded}
    mix = montage(parts)
    path = out / f"{clip['clip']:03d}_{clip.get('fase', 'x')}.wav"
    sf.write(path, mix, SR, subtype="PCM_24")
    qa["total_s"] = round(len(mix) / SR, 2)
    qa["archivo"] = str(path)
    (folder / "qa.json").write_text(json.dumps(qa, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"clip {clip['clip']} -> {path} ({qa['total_s']} s)", flush=True)
    return qa


def live(story: Path, out: Path, cfg: dict, voices: Voices, takes: int, poll: float = 2.0) -> None:
    """Voice each transmission as soon as it is written, deliver it to the PC's line and register it."""
    import entregar
    import registro
    from comun import read_jsonl

    done = {e["clip"] for e in read_jsonl(story / "registro.jsonl")}
    print(f"en vivo: esperando transmisiones nuevas en {story / 'clips.jsonl'}", flush=True)
    while True:
        for clip in read_jsonl(story / "clips.jsonl"):
            if clip["clip"] in done:
                continue
            started = time.time()
            qa = render(clip, voices, cfg, out, takes)
            done.add(clip["clip"])
            if qa.get("descartado"):
                continue
            entregar.deliver_umbral([clip["clip"]])
            entregar.push(entregar.WORKTREE, f"Umbral {clip['clip']:03d} (en vivo)")
            registro.main([str(clip["clip"]), "--nota", "emitido en vivo"])
            done.add(clip["clip"])
            print(f"clip {clip['clip']} entregado a la línea {time.time() - started:.0f} s después de escrito",
                  flush=True)
        time.sleep(poll)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("clips", type=int, nargs="*")
    ap.add_argument("--continuo", action="store_true", help="live mode: voice, deliver and register each new clip")
    ap.add_argument("--tomas", type=int, default=TAKES)
    ap.add_argument("--historia", type=Path, default=STORY)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    cfg = load_config(args.historia)
    clips = [get_clip(args.historia, n) for n in args.clips]
    for clip in clips:  # fail fast on a clip the director did not allow
        for line in clip["lineas"]:
            voice_of(line, clip, cfg)
    voices = Voices(cfg)
    for clip in clips:
        render(clip, voices, cfg, args.out, args.tomas)
    if args.continuo:
        live(args.historia, args.out, cfg, voices, args.tomas)
    return 0


if __name__ == "__main__":
    sys.exit(main())
