"""Misión Umbral — the retrospective, run every time recording is paused or stopped.

    python tools/umbral/retrospectiva.py            # writes historias/umbral/retrospectivas/<fecha>.md

It gathers registro.jsonl and elementos.json into objective data: the tension curve and the arc, the narrative
elements (open threads and for how long, resolved too fast, repeated), who spoke (solos, central, station, voices,
temperatures), what worked (approved first time vs redone, by voice, temperature, element type and marks, WER by
voice) and the spent words. The AI then writes the "Lectura" section of that file and adds what it learned to
historias/umbral/aprendizajes.md (add_learnings), which it reads before writing in every session.
"""
from __future__ import annotations

import argparse
import collections
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from comun import STORY, read_json, read_jsonl  # noqa: E402

STALE = 6  # an open thread untouched for this many transmissions is flagged


def data(register: list[dict], catalog: dict) -> dict:
    n = len(register)
    last = register[-1]["clip"] if register else 0
    who = [e["director"].get("interlocutor") for e in register]
    by_voice = collections.defaultdict(lambda: {"usos": 0, "rehechos": 0, "wer": []})
    by_temp = collections.defaultdict(lambda: {"usos": 0, "a_la_primera": 0})
    for e in register:
        first = e["usuario"]["aprobado_a_la_primera"]
        for line in e["lineas"]:
            v = by_voice[line.get("voz") or "?"]
            v["usos"] += 1
            v["rehechos"] += e["usuario"]["rehechos"]
            if line.get("wer") is not None:
                v["wer"].append(line["wer"])
            if line.get("text_temp") is not None:
                t = by_temp[line["text_temp"]]
                t["usos"] += 1
                t["a_la_primera"] += first
    by_type = collections.defaultdict(lambda: {"usos": 0, "a_la_primera": 0})
    marks_ok = collections.Counter()
    marks_all = collections.Counter()
    for e in register:
        for el in e["elementos"]:
            by_type[el.get("tipo")]["usos"] += 1
            by_type[el.get("tipo")]["a_la_primera"] += e["usuario"]["aprobado_a_la_primera"]
        for line in e["lineas"]:
            for mark, count in line.get("marcas", {}).items():
                marks_all[mark] += count
                if e["usuario"]["aprobado_a_la_primera"]:
                    marks_ok[mark] += count
    words = collections.Counter(w for e in register for w in e.get("palabras", []))
    open_threads, too_fast = [], []
    for name, item in catalog.items():
        if item.get("estado") != "resuelto":
            open_threads.append({"nombre": name, "tipo": item.get("tipo"), "desde": item.get("primer_clip"),
                                 "ultimo": item.get("ultimo_clip"),
                                 "sin_tocar": last - (item.get("ultimo_clip") or last)})
        elif len(item.get("apariciones", [])) <= 1:
            too_fast.append(name)
    return {
        "transmisiones": n,
        "tension": [(e["clip"], e["etapa"].get("tension"), e["etapa"].get("fase")) for e in register],
        "fases": collections.Counter(e["etapa"].get("fase") for e in register),
        "solos_pct": round(100 * who.count(None) / n) if n else 0,
        "interlocutores": collections.Counter(w for w in who if w),
        "voces": {v: {"usos": d["usos"], "rehechos": d["rehechos"],
                      "wer": round(sum(d["wer"]) / len(d["wer"]), 2) if d["wer"] else None}
                  for v, d in by_voice.items()},
        "temperaturas": dict(by_temp),
        "tipos": dict(by_type),
        "marcas": {"todas": dict(marks_all), "en_aprobados_a_la_primera": dict(marks_ok)},
        "aprobados_a_la_primera": sum(e["usuario"]["aprobado_a_la_primera"] for e in register),
        "hilos_abiertos": sorted(open_threads, key=lambda t: -t["sin_tocar"]),
        "estancados": [t["nombre"] for t in open_threads if t["sin_tocar"] >= STALE],
        "resueltos_rapido": too_fast,
        "repetidas": [(w, c) for w, c in words.most_common() if c >= 2],
    }


def render(d: dict, when: str) -> str:
    out = [f"# Retrospectiva {when}", "", f"{d['transmisiones']} transmisiones aprobadas · "
           f"{d['aprobados_a_la_primera']} a la primera · Víctor solo en el {d['solos_pct']} %", ""]
    out += ["## Curva de tensión y arco", "| Clip | Tensión | Fase |", "|---|---|---|"]
    out += [f"| {c} | {'▮' * round((t or 0) * 10)} {t} | {f} |" for c, t, f in d["tension"]]
    out += ["", "Fases: " + ", ".join(f"{f} {n}" for f, n in d["fases"].items()), ""]
    out += ["## Elementos narrativos", "**Hilos abiertos** (más tiempo sin tocar primero):"]
    out += [f"- {t['nombre']} ({t['tipo']}): desde el clip {t['desde']}, último {t['ultimo']}, "
            f"{t['sin_tocar']} sin tocar" for t in d["hilos_abiertos"]] or ["- ninguno"]
    out += [f"- Estancados (≥ {STALE} sin tocar): {', '.join(d['estancados']) or 'ninguno'}",
            f"- Resueltos en una sola aparición: {', '.join(d['resueltos_rapido']) or 'ninguno'}", ""]
    out += ["## Quién habló", "Interlocutores: " + (", ".join(f"{k} {v}" for k, v in d["interlocutores"].items())
                                                    or "ninguno"), "",
            "| Voz | Usos | Rehechos | WER medio |", "|---|---|---|---|"]
    out += [f"| {v} | {x['usos']} | {x['rehechos']} | {x['wer']} |" for v, x in sorted(d["voces"].items())]
    out += ["", "## Qué funcionó", "| Temperatura | Líneas | De clips aprobados a la primera |", "|---|---|---|"]
    out += [f"| {t} | {x['usos']} | {x['a_la_primera']} |" for t, x in sorted(d["temperaturas"].items())]
    out += ["", "| Tipo de elemento | Usos | En aprobados a la primera |", "|---|---|---|"]
    out += [f"| {t} | {x['usos']} | {x['a_la_primera']} |" for t, x in sorted(d["tipos"].items(), key=str)]
    out += ["", f"Marcas (todas): {d['marcas']['todas']} · en aprobados a la primera: "
                f"{d['marcas']['en_aprobados_a_la_primera']}", ""]
    out += ["## Palabras e imágenes gastadas",
            ", ".join(f"{w} ({c})" for w, c in d["repetidas"]) or "ninguna repetida", ""]
    out += ["## Lectura (la escribe la IA)", "- Qué funcionó:", "- Qué se agotó:", "- Qué tensión falta:",
            "- Qué antagonismo crece o se diluye:", "- Voces y cadencias a favorecer o descartar:",
            "- Propuestas de ajuste (director, escaleta) — se aplican solo con la aprobación del usuario:", ""]
    return "\n".join(out)


def add_learnings(path: Path, when: str, points: list[str]) -> None:
    """Append a dated block to aprendizajes.md; earlier learnings are never overwritten."""
    previous = path.read_text(encoding="utf-8") if path.exists() else "# Aprendizajes de Misión Umbral\n"
    block = f"\n## {when}\n" + "".join(f"- {p}\n" for p in points)
    path.write_text(previous.rstrip("\n") + "\n" + block, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--historia", type=Path, default=STORY)
    ap.add_argument("--fecha", default=date.today().isoformat())
    args = ap.parse_args(argv)
    register = read_jsonl(args.historia / "registro.jsonl")
    catalog = read_json(args.historia / "elementos.json", {})
    folder = args.historia / "retrospectivas"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{args.fecha}.md"
    n = 2
    while path.exists():
        path = folder / f"{args.fecha}_{n}.md"
        n += 1
    path.write_text(render(data(register, catalog), args.fecha), encoding="utf-8")
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
