"""Misión Umbral — record an approved transmission: the stage, the director's decision, the narrative elements and
the voice resources go to registro.jsonl; estado.json and elementos.json are updated.

    python tools/umbral/registro.py <clip> [--rehechos N] [--nota "lo que dijo el usuario"]

Run it only after the user approves the clip. The QA of each line is read from out/umbral/<nnn>/qa.json.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from comun import OUT, STORY, append_jsonl, get_clip, keywords, marks, read_json, read_jsonl, write_json  # noqa: E402


def entry_for(clip: dict, qa: dict, redone: int, note: str) -> dict:
    lines = []
    for k, line in enumerate(clip["lineas"], 1):
        q = qa.get(str(k), {})
        lines.append({"quien": line["quien"], "texto": line["texto"], "voz": q.get("voz"),
                      "text_temp": q.get("text_temp"), "dur_s": q.get("dur_s"), "wer": q.get("wer"),
                      "marcas": marks(line["texto"])})
    said = " ".join(line["texto"] for line in clip["lineas"] if line["quien"] == "victor")
    return {
        "clip": clip["clip"], "fecha": date.today().isoformat(),
        "etapa": {k: clip.get(k) for k in ("vuelta", "fase", "cara_oculta", "tension")},
        "beat": clip.get("beat", {}), "director": clip.get("director", {}),
        "elementos": clip.get("elementos", []), "emocion": clip.get("emocion"),
        "lineas": lines, "palabras": sorted(set(keywords(said))),
        "dur_s": qa.get("total_s"), "usuario": {"aprobado_a_la_primera": redone == 0, "rehechos": redone,
                                                "nota": note},
    }


def update_state(state: dict, entry: dict, cfg_voice_of=None) -> dict:
    state = dict(state)
    who = entry["director"].get("interlocutor")
    state["historial"] = state.get("historial", []) + [who]
    if who:
        state.setdefault("ultima_voz", {})[who] = entry["director"].get("voz")
    for key in ("vuelta", "fase", "cara_oculta"):
        if entry["etapa"].get(key) is not None:
            state[key] = entry["etapa"][key]
    state["ultimo_clip"] = entry["clip"]
    return state


def update_elements(catalog: dict, entry: dict) -> dict:
    catalog = dict(catalog)
    for el in entry["elementos"]:
        item = catalog.setdefault(el["nombre"], {"tipo": el.get("tipo"), "descripcion": el.get("descripcion"),
                                                 "primer_clip": entry["clip"], "apariciones": []})
        item["apariciones"].append({"clip": entry["clip"], "estado": el.get("estado"), "con": el.get("con")})
        item["estado"] = el.get("estado")
        item["ultimo_clip"] = entry["clip"]
        if el.get("descripcion"):
            item["descripcion"] = el["descripcion"]
    return catalog


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("clip", type=int)
    ap.add_argument("--rehechos", type=int, default=0)
    ap.add_argument("--nota", default="")
    ap.add_argument("--historia", type=Path, default=STORY)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    story = args.historia
    if any(e["clip"] == args.clip for e in read_jsonl(story / "registro.jsonl")):
        print(f"el clip {args.clip} ya está registrado")
        return 1
    clip = get_clip(story, args.clip)
    qa = read_json(args.out / f"{args.clip:03d}" / "qa.json", {})
    entry = entry_for(clip, qa, args.rehechos, args.nota)
    append_jsonl(story / "registro.jsonl", entry)
    write_json(story / "estado.json", update_state(read_json(story / "estado.json", {}), entry))
    write_json(story / "elementos.json", update_elements(read_json(story / "elementos.json", {}), entry))
    print(f"clip {args.clip} registrado: {len(entry['elementos'])} elemento(s), interlocutor "
          f"{entry['director'].get('interlocutor') or 'ninguno'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
