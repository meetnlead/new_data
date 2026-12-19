"""Build the radio version of dry Spanish takes from any engine and check them with Whisper in Spanish.

    PYTHONPATH=src /opt/monologos/venv/bin/python tools/umbral/montar.py out/umbral_es/chatterbox 52 70 91

Each <engine dir>/<nnn>/ holds <k>_<quien>.wav (dry, 48 kHz) and meta.json (from motor_*.py). Writes
<engine dir>/<nnn>_<fase>.wav (radio, the treatment of guion/traspaso.md per character) and adds the WER to meta.json.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))

from comun import STORY, load_config, wer  # noqa: E402
from radio import SR, montage, treat  # noqa: E402

RADIO_OF = {"victor": "piloto", "central": "directora", "estacion": "capitan"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("engine_dir", type=Path)
    ap.add_argument("clips", type=int, nargs="+")
    ap.add_argument("--sin-whisper", action="store_true")
    args = ap.parse_args(argv)
    cfg = load_config(STORY)
    asr = None
    if not args.sin_whisper:
        from faster_whisper import WhisperModel

        asr = WhisperModel("small", device="cpu", compute_type="int8")
    for n in args.clips:
        folder = args.engine_dir / f"{n:03d}"
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        parts = []
        for line in meta["lineas"]:
            audio, sr = sf.read(folder / line["archivo"], dtype="float32")
            assert sr == SR, sr
            parts.append(treat(audio, cfg["radio"][RADIO_OF[line["quien"]]]))
            if asr is not None:
                x16 = np.interp(np.arange(0, len(audio), 3.0), np.arange(len(audio)), audio).astype(np.float32)
                segs, _ = asr.transcribe(x16, language="es", beam_size=3)
                line["oido"] = " ".join(s.text.strip() for s in segs)
                line["wer"] = round(wer(line["texto"], line["oido"]), 2)
        mix = montage(parts)
        path = args.engine_dir / f"{n:03d}_{meta.get('fase') or 'x'}.wav"
        sf.write(path, mix, SR, subtype="PCM_24")
        meta["radio"] = path.name
        meta["total_s"] = round(len(mix) / SR, 2)
        (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        resumen = " · ".join(f"{l['quien']} WER {l.get('wer')} «{l.get('oido', '')}»" for l in meta["lineas"])
        print(f"{n:03d} -> {path.name} ({meta['total_s']} s) · {resumen}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
