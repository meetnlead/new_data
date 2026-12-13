"""Shared helpers for Misión Umbral: story files, JSON lines, Spanish word normalisation and WER."""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
STORY = ROOT / "historias" / "umbral"
OUT = ROOT / "out" / "umbral"

STOPWORDS = set("""
a al algo algun alguna alguno allá alla aqui aquí arriba asi así aun aún bien cada como con contra cual cuando de del
desde donde dos el ella ellas ello ellos en entre era eres es esa ese eso esta este esto estoy fue hay la las le les lo
los mas más me mi mis muy nada ni no nos nosotros o otra otro para pero poco por porque que qué se sea ser si sí sin
sobre solo sólo son su sus tan te tengo tiene todo todos tu tú un una uno unos usted ya yo cambio fuera aquí central
estación estacion víctor victor
about after again all also and any are because been before being but can could did does doing down from have here
into just like more need over really right should some still than that their them then there these they this those
through very want well were what when where which while will with would your yours station central over
""".split())


def load_config(story: Path = STORY) -> dict:
    return yaml.safe_load((story / "voces.yaml").read_text(encoding="utf-8"))


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_jsonl(path: Path, record: dict) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def get_clip(story: Path, n: int) -> dict:
    for clip in read_jsonl(story / "clips.jsonl"):
        if clip["clip"] == n:
            return clip
    raise KeyError(f"no clip {n} in {story / 'clips.jsonl'}")


def words(text: str) -> list[str]:
    """Lower-case words without accents (ñ kept), for WER and keyword counts."""
    text = text.lower().replace("ñ", "\0")  # keep ñ: NFKD would split it into n + tilde
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return re.findall(r"[a-zñ]+", text.replace("\0", "ñ"))


def wer(ref: str, hyp: str) -> float:
    r, h = words(ref), words(hyp)
    d = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        prev, d[0] = d[0], i
        for j, hw in enumerate(h, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (rw != hw))
    return d[len(h)] / max(1, len(r))


def keywords(text: str) -> list[str]:
    """Content words of five letters or more (what the retrospective counts as 'said')."""
    return [w for w in words(text) if len(w) >= 5 and w not in STOPWORDS]


MARKS = {
    "pausa": re.compile(r"\.\.\.|…"),
    "corte": re.compile(r"—"),
    "muletilla": re.compile(r"\b(eh|em|este|bueno|uh|um|well)\b", re.I),
    "mayusculas": re.compile(r"\b[A-ZÁÉÍÓÚÑ]{3,}\b"),
    "etiqueta": re.compile(r"\[[a-z ]+\]"),
}


def marks(text: str) -> dict[str, int]:
    return {name: len(rx.findall(text)) for name, rx in MARKS.items() if rx.findall(text)}
