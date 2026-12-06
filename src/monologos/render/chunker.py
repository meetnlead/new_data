"""Split paragraphs into short chunks the TTS can voice reliably."""

from __future__ import annotations

import re

_ABBREVS = ["Mr", "Mrs", "Ms", "Dr", "St", "Sr", "Sra", "Jr", "vs", "Mt"]
_ABBREV = "".join(rf"(?<!\b{a}\.)" for a in _ABBREVS)
_SENT_END = re.compile(r"(?<=[.!?…])" + _ABBREV + r"[\"”’)]*\s+")
_SOFT_BREAK = re.compile(r"(?<=[,;:—–])\s+")


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    return [s.strip() for s in _SENT_END.split(text) if s.strip()]


def _split_long(sentence: str, max_chars: int) -> list[str]:
    if len(sentence) <= max_chars:
        return [sentence]
    pieces: list[str] = []
    cur = ""
    for part in _SOFT_BREAK.split(sentence):
        if cur and len(cur) + 1 + len(part) > max_chars:
            pieces.append(cur)
            cur = part
        else:
            cur = f"{cur} {part}".strip()
    if cur:
        pieces.append(cur)
    out: list[str] = []
    for p in pieces:  # still too long (no punctuation): cut on word boundaries
        while len(p) > max_chars:
            cut = p.rfind(" ", 0, max_chars)
            cut = cut if cut > 0 else max_chars
            out.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            out.append(p)
    return out


def chunk_paragraph(text: str, max_chars: int = 220, max_sentences: int = 3) -> list[str]:
    """Group sentences into chunks of at most `max_sentences` sentences and `max_chars` characters."""
    sentences: list[str] = []
    for s in split_sentences(text):
        sentences.extend(_split_long(s, max_chars))
    chunks: list[str] = []
    cur: list[str] = []
    for s in sentences:
        candidate = " ".join(cur + [s])
        if cur and (len(cur) >= max_sentences or len(candidate) > max_chars):
            chunks.append(" ".join(cur))
            cur = [s]
        else:
            cur.append(s)
    if cur:
        chunks.append(" ".join(cur))
    return chunks
