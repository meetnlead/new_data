"""Misión Umbral: the director (who answers Víctor), the register and the retrospective."""

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "umbral"))

import comun  # noqa: E402
import director  # noqa: E402
import registro  # noqa: E402
import retrospectiva  # noqa: E402

CFG = comun.load_config(ROOT / "historias" / "umbral")


def test_far_side_leaves_victor_alone():
    for n in range(50):
        d = director.decide(n, {"cara_oculta": True, "conflicto": "x", "necesita_par": True}, {}, CFG)
        assert d["interlocutor"] is None and "cara oculta" in d["razon"]


def test_conflict_brings_the_central_never_the_station():
    seen = {director.decide(n, {"conflicto": "falla"}, {}, CFG)["interlocutor"] for n in range(200)}
    assert seen == {"central", None}  # p 0.8: sometimes the conflict meets silence


def test_a_peer_brings_the_station():
    seen = {director.decide(n, {"necesita_par": True}, {}, CFG)["interlocutor"] for n in range(200)}
    assert seen == {"estacion", None}
    assert director.decide(1, {}, {}, CFG)["interlocutor"] is None


def test_same_choir_never_twice_in_a_row_and_voice_never_repeats():
    state = {"historial": ["central"], "ultima_voz": {"estacion": "v2/es_speaker_4"}}
    for n in range(100):
        assert director.decide(n, {"conflicto": "x"}, state, CFG)["interlocutor"] is None
        d = director.decide(n, {"necesita_par": True}, state, CFG)
        assert d["voz"] != "v2/es_speaker_4"
        if d["text_temp"] is not None:
            assert 0.75 <= d["text_temp"] <= 0.95


def test_same_seed_same_decision():
    beat = {"conflicto": "x"}
    assert director.decide(7, beat, {}, CFG) == director.decide(7, beat, {}, CFG)


def test_most_transmissions_are_victor_alone():
    rng = random.Random(1)
    state = {"historial": [], "ultima_voz": {}}
    for n in range(1, 201):
        r = rng.random()
        beat = {"cara_oculta": r < 0.15, "conflicto": "x" if 0.15 <= r < 0.5 else None,
                "necesita_par": 0.5 <= r < 0.8}
        d = director.decide(n, beat, state, CFG)
        state["historial"].append(d["interlocutor"])
    solos = state["historial"].count(None) / 200
    assert 0.6 <= solos <= 0.8, solos


def _entry(clip, who, voice, temp, redone, elements, text, tension):
    return {"clip": clip, "etapa": {"vuelta": 2, "fase": "orbita", "cara_oculta": False, "tension": tension},
            "director": {"interlocutor": who, "voz": voice}, "elementos": elements,
            "lineas": [{"quien": "victor", "texto": text, "voz": "v2/es_speaker_2", "text_temp": 0.85, "wer": 0.1,
                        "marcas": comun.marks(text)}],
            "palabras": sorted(set(comun.keywords(text))),
            "usuario": {"aprobado_a_la_primera": redone == 0, "rehechos": redone, "nota": ""}}


def test_register_updates_state_and_catalog(tmp_path):
    clip = {"clip": 2, "vuelta": 2, "fase": "orbita", "tension": 0.6,
            "director": {"interlocutor": "central", "voz": "v2/es_speaker_5", "text_temp": 0.77},
            "elementos": [{"tipo": "conflicto", "nombre": "excrutor", "estado": "abierto", "con": "central"}],
            "lineas": [{"quien": "victor", "texto": "El excrutor lateral... no encendió."},
                       {"quien": "central", "texto": "Aplique el procedimiento siete."}]}
    qa = {"1": {"voz": "v2/es_speaker_2", "text_temp": 0.85, "wer": 0.1, "dur_s": 4.0},
          "2": {"voz": "v2/es_speaker_5", "text_temp": 0.77, "wer": 0.0, "dur_s": 3.0}, "total_s": 9.0}
    entry = registro.entry_for(clip, qa, 1, "más seco")
    assert entry["lineas"][0]["marcas"] == {"pausa": 1} and "excrutor" in entry["palabras"]
    assert entry["usuario"] == {"aprobado_a_la_primera": False, "rehechos": 1, "nota": "más seco"}
    state = registro.update_state({"historial": [None]}, entry)
    assert state["historial"] == [None, "central"] and state["ultima_voz"]["central"] == "v2/es_speaker_5"
    catalog = registro.update_elements({}, entry)
    assert catalog["excrutor"]["primer_clip"] == 2 and catalog["excrutor"]["estado"] == "abierto"


def test_retrospective_data(tmp_path):
    reg = [_entry(1, None, None, None, 0, [{"tipo": "certeza", "nombre": "padre"}], "La Luna pasa lenta.", 0.2),
           _entry(2, "central", "v2/es_speaker_5", 0.77, 2,
                  [{"tipo": "conflicto", "nombre": "excrutor"}], "El excrutor no encendió... lenta la Luna.", 0.6)]
    for _ in range(7):
        reg.append(_entry(len(reg) + 1, None, None, None, 0, [], "Rutina tranquila.", 0.3))
    catalog = {"excrutor": {"tipo": "conflicto", "estado": "abierto", "primer_clip": 2, "ultimo_clip": 2,
                            "apariciones": [{"clip": 2}]},
               "padre": {"tipo": "certeza", "estado": "resuelto", "primer_clip": 1, "ultimo_clip": 1,
                         "apariciones": [{"clip": 1}]}}
    d = retrospectiva.data(reg, catalog)
    assert d["transmisiones"] == 9 and d["solos_pct"] == 89
    assert d["tension"][1] == (2, 0.6, "orbita")
    assert d["hilos_abiertos"][0]["nombre"] == "excrutor" and d["hilos_abiertos"][0]["sin_tocar"] == 7
    assert d["estancados"] == ["excrutor"] and d["resueltos_rapido"] == ["padre"]
    assert ("rutina", 7) in d["repetidas"] and dict(d["repetidas"])["lenta"] == 2
    assert d["voces"]["v2/es_speaker_2"]["rehechos"] == 2
    text = retrospectiva.render(d, "2026-12-13")
    assert "## Lectura (la escribe la IA)" in text and "excrutor" in text


def test_learnings_accumulate(tmp_path):
    path = tmp_path / "aprendizajes.md"
    retrospectiva.add_learnings(path, "2026-12-13", ["la central fría funciona"])
    retrospectiva.add_learnings(path, "2026-12-20", ["menos balizas"])
    text = path.read_text()
    assert "la central fría funciona" in text and "menos balizas" in text and text.count("## ") == 2


def test_spanish_words_and_wer():
    assert comun.words("Aquí Víctor, año ÑANDÚ") == ["aqui", "victor", "año", "ñandu"]
    assert comun.wer("Víctor, recibido.", "victor recibido") == 0


def test_victor_temperature_range_is_drawn_per_clip_and_reproducible():
    import escena

    ranged = {"victor": {"text_temp": [0.90, 0.95]}, "semilla": 4100}
    temps = {escena.victor_temp(ranged, n) for n in range(1, 60)}
    assert all(0.90 <= t <= 0.95 for t in temps) and len(temps) > 1
    assert escena.victor_temp(ranged, 7) == escena.victor_temp(ranged, 7)
    assert escena.victor_temp({"victor": {"text_temp": 0.85}, "semilla": 1}, 3) == 0.85


def test_babble_is_never_delivered(tmp_path):
    import numpy as np
    import escena

    class Babbler:
        last_history = {"semantic_prompt": np.zeros(1), "coarse_prompt": np.zeros((2, 1)), "fine_prompt": np.zeros((8, 1))}
        takes = 0

        def take(self, text, voice, temp, seed):
            Babbler.takes += 1
            return np.zeros(24000, "float32")

        def heard(self, audio):
            return "luxobia vialis bist no spite"

    clip = {"clip": 9, "fase": "orbita", "director": {"interlocutor": None},
            "lineas": [{"quien": "victor", "texto": "La válvula dos cerró por fin."}]}
    strict = {**CFG, "descartar_balbuceo": True}
    qa = escena.render(clip, Babbler(), strict, tmp_path)
    assert qa["descartado"][0]["linea"] == 1 and Babbler.takes == escena.MAX_TAKES
    assert (tmp_path / "009" / "descartado.json").exists() and not (tmp_path / "009_orbita.wav").exists()


def test_babbling_interlocutor_is_dropped_and_victor_stays(tmp_path, monkeypatch):
    import numpy as np
    import escena

    class Half:
        last_history = {"semantic_prompt": np.zeros(1), "coarse_prompt": np.zeros((2, 1)), "fine_prompt": np.zeros((8, 1))}
        voice = None

        def take(self, text, voice, temp, seed):
            Half.voice = voice
            return np.full(24000, 0.01, "float32")

        def heard(self, audio):
            return "Central, are those lights ours?" if Half.voice == "v2/en_speaker_6" else "addie turacene crowd"

    monkeypatch.setattr(escena, "treat", lambda audio, cfg: (audio, audio[:10]))
    clip = {"clip": 8, "fase": "orbita",
            "director": {"interlocutor": "central", "voz": "v2/en_speaker_0", "text_temp": 0.8},
            "lineas": [{"quien": "victor", "texto": "Central, are those lights ours?"},
                       {"quien": "central", "texto": "Negative, Victor. Stay on procedure."}]}
    qa = escena.render(clip, Half(), {**CFG, "descartar_balbuceo": True}, tmp_path)
    assert "descartado" not in qa and qa["2"]["omitida"] is True
    assert (tmp_path / "008_orbita.wav").exists()


def test_continuous_mode_keeps_one_take_whatever_it_sounds_like(tmp_path, monkeypatch):
    import numpy as np
    import escena

    class Babbler:
        last_history = {"semantic_prompt": np.zeros(1), "coarse_prompt": np.zeros((2, 1)), "fine_prompt": np.zeros((8, 1))}
        takes = 0

        def take(self, text, voice, temp, seed):
            Babbler.takes += 1
            return np.full(24000, 0.01, "float32")

        def heard(self, audio):
            return "luxobia vialis"

    monkeypatch.setattr(escena, "treat", lambda audio, cfg: (audio, audio[:10]))
    clip = {"clip": 10, "fase": "orbita", "director": {"interlocutor": None},
            "lineas": [{"quien": "victor", "texto": "Valve two is holding."}]}
    assert CFG["descartar_balbuceo"] is False
    qa = escena.render(clip, Babbler(), CFG, tmp_path)
    assert "descartado" not in qa and Babbler.takes == 1 and (tmp_path / "010_orbita.wav").exists()


def test_spanish_script_matches_what_was_broadcast():
    import re

    es = comun.read_jsonl(ROOT / "historias" / "umbral" / "clips_es.jsonl")
    reg = {e["clip"]: e for e in comun.read_jsonl(ROOT / "historias" / "umbral" / "registro.jsonl")}
    assert len(es) == len([n for n in reg if n >= 6])
    for clip in es:
        broadcast = reg[clip["clip"]]["lineas"]
        assert [l["quien"] for l in clip["lineas"]] == [l["quien"] for l in broadcast], clip["clip"]
        for line in clip["lineas"]:
            assert line["texto"] and not re.search(r"\d", line["texto"]), clip["clip"]
            assert "Truck" not in line["texto"], clip["clip"]
