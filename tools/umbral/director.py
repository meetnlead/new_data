"""Misión Umbral — the director: decides who answers Víctor in the next transmission, before it is written.

    python tools/umbral/director.py <clip> '{"fase": "orbita", "conflicto": "...", "necesita_par": false,
                                           "cara_oculta": false, "tension": 0.6}'

Rules, in order (historias/umbral/README.md):
1. Far side of the Moon (radio blocked): nobody answers.
2. Brake: in the last `ventana` transmissions fewer than `min_solos` solos of Víctor -> this one is solo.
3. Conflict -> the central (Earth) answers with probability p; otherwise the conflict meets silence.
4. Víctor needs a peer -> the station answers with probability p.
5. Otherwise Víctor is alone. A choir never answers two transmissions in a row; at most one choir per clip.
The voice is drawn from the choir without repeating its last one, and the text temperature from text_temp_coros.
Seeded with the story seed and the clip number: the same clip and history give the same decision.
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from comun import STORY, load_config, read_json  # noqa: E402


def decide(clip: int, beat: dict, state: dict, cfg: dict) -> dict:
    rng = random.Random(int(cfg["semilla"]) * 100003 + int(clip))
    history: list = state.get("historial", [])
    decision = {"clip": clip, "interlocutor": None, "voz": None, "text_temp": None,
                "semilla": int(cfg["semilla"]) * 100003 + int(clip)}

    def solo(reason: str) -> dict:
        decision["razon"] = reason
        return decision

    if beat.get("cara_oculta"):
        return solo("cara oculta: la radio está bloqueada, nadie contesta")
    window, min_solos = cfg["freno"]["ventana"], cfg["freno"]["min_solos"]
    recent = history[-window:]
    solos = sum(1 for h in recent if h is None) + (window - len(recent))
    if solos < min_solos:
        return solo(f"freno: solo {solos} solos de Víctor en las últimas {window}; esta es solo")
    if beat.get("conflicto"):
        choir, why = "central", "conflicto"
    elif beat.get("necesita_par"):
        choir, why = "estacion", "necesita a un par"
    else:
        return solo("sin conflicto ni necesidad de un par: Víctor solo")
    if history and history[-1] == choir:
        return solo(f"{why}, pero la {choir} habló en la transmisión anterior: esta vez, silencio")
    p = float(cfg["coros"][choir]["p"])
    draw = rng.random()
    if draw >= p:
        return solo(f"{why} → {choir} (p {p}), pero el sorteo dio {draw:.2f}: nadie contesta")
    last = state.get("ultima_voz", {}).get(choir)
    voices = [v for v in cfg["coros"][choir]["voces"] if v != last] or cfg["coros"][choir]["voces"]
    lo, hi = cfg["text_temp_coros"]
    decision.update(interlocutor=choir, voz=rng.choice(voices), text_temp=round(rng.uniform(lo, hi), 2),
                    razon=f"{why} → {choir} (p {p}, sorteo {draw:.2f})")
    return decision


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 2:
        print(__doc__)
        return 2
    cfg = load_config(STORY)
    state = read_json(STORY / "estado.json", {})
    print(json.dumps(decide(int(argv[0]), json.loads(argv[1]), state, cfg), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
