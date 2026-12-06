"""Endless script generation: one segment at a time, appended to script.jsonl (resumable)."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from pathlib import Path

from pydantic import ValidationError

from ..context import Context
from ..llm.base import LLMClient, LLMError, parse_json
from . import prompts
from .memory import Memory
from .models import Paragraph, Segment, append_segment, dump_json, read_script, write_markdown

log = logging.getLogger(__name__)

_TAG_RE = re.compile(r"\s*(\[[^\]]{1,30}\]|\*[^*]{1,40}\*|<[^>]{1,20}>)\s*")
_ACTION_WORDS = re.compile(r"sigh|laugh|chuckle|gasp|breath|pause|cough|whisper|sob|groan|silence|clears", re.I)


def _trigrams(text: str) -> set[tuple[str, str, str]]:
    w = re.findall(r"\w+", text.lower())
    return {tuple(w[i : i + 3]) for i in range(len(w) - 2)}


def similarity(a: str, b: str) -> float:
    ta, tb = _trigrams(a), _trigrams(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def clean_text(text: str, nonverbal: bool) -> str:
    """Strip markup the TTS would read aloud; keep allowed non-verbal tags when enabled."""
    allowed = set(prompts.NONVERBAL_TAGS) if nonverbal else set()

    def repl(m: re.Match) -> str:
        tag = m.group(1).strip()
        if tag.lower() in allowed:
            return f" {tag.lower()} "
        inner = tag.strip("*").strip()
        if tag.startswith("*") and " " not in inner and not _ACTION_WORDS.search(inner):
            return f" {inner} "  # *emphasis* -> keep the word; *multi word actions* are dropped
        return " "

    text = _TAG_RE.sub(repl, text)
    text = text.replace("#", "").replace("_", " ")
    return re.sub(r"\s+", " ", text).strip()


class ScriptGenerator:
    """Writes the monologue segment by segment.

    Files in `out_dir`:
      script.jsonl       one Segment per line (source of truth; hand-editable)
      script_state.json  memory snapshot so a new session can resume
      script.md          readable view
    """

    def __init__(self, ctx: Context, llm: LLMClient, out_dir: Path, *, repeat_threshold: float = 0.5,
                 max_attempts: int = 3):
        self.ctx = ctx
        self.llm = llm
        self.out_dir = Path(out_dir)
        self.script_path = self.out_dir / "script.jsonl"
        self.state_path = self.out_dir / "script_state.json"
        self.repeat_threshold = repeat_threshold
        self.max_attempts = max_attempts
        self.segments: list[Segment] = read_script(self.script_path)
        self.memory = self._load_memory()

    # ---- state -------------------------------------------------------------------------------
    def _load_memory(self) -> Memory:
        if self.state_path.exists():
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            mem = Memory.from_dict(data.get("memory", {}))
            if data.get("segments", 0) == len(self.segments):
                return mem
            log.warning("script_state.json is out of sync with script.jsonl; rebuilding memory from the script")
        mem = Memory()
        for seg in self.segments:  # cheap rebuild: no summary, but recent window and beats restored
            mem.add([p.text for p in seg.paragraphs], seg.beat)
        mem.recent = mem.recent[-mem.window :]
        return mem

    def _save_state(self) -> None:
        dump_json(self.state_path, {"segments": len(self.segments), "memory": self.memory.to_dict()})
        write_markdown(self.out_dir / "script.md", self.ctx.title, self.segments)

    @property
    def minutes_written(self) -> float:
        return sum(s.words for s in self.segments) / self.ctx.words_per_minute

    def done(self) -> bool:
        total = self.ctx.total_minutes
        return total is not None and self.minutes_written >= total

    # ---- generation --------------------------------------------------------------------------
    def _focus_for(self, index: int) -> str:
        els = self.ctx.narrative_elements
        return els[(index - 1) % len(els)] if els else ""

    def _ask_segment(self, index: int, drift: float, focus: str) -> Segment:
        schema = prompts.segment_schema(self.ctx)
        temperature = min(1.3, self.ctx.llm.temperature + 0.4 * drift)
        avoid = ""
        last_error: Exception | None = None
        best: Segment | None = None
        for attempt in range(self.max_attempts):
            messages = [
                {"role": "system", "content": prompts.system_prompt(self.ctx)},
                {"role": "user", "content": prompts.segment_request(
                    self.ctx, self.memory, index=index, drift=drift, focus=focus, avoid=avoid)},
            ]
            try:
                data = parse_json(self.llm.chat(messages, schema=schema, temperature=temperature))
                seg = self._to_segment(data, index, drift, focus)
            except (LLMError, ValidationError, ValueError, TypeError) as exc:
                last_error = exc
                log.warning("segment %d attempt %d: bad reply (%s)", index, attempt + 1, exc)
                continue
            best = seg
            repeated = self._repeated_text(seg)
            if repeated is None:
                return seg
            avoid = repeated[:200]
            log.info("segment %d attempt %d repeats earlier text; retrying", index, attempt + 1)
        if best is not None:  # accept the repetition rather than stall an endless run
            return best
        raise LLMError(f"could not get a valid segment {index}: {last_error}")

    def _to_segment(self, data: dict, index: int, drift: float, focus: str) -> Segment:
        allowed = {e.lower(): e for e in self.ctx.emotions}
        paragraphs = []
        for item in data.get("paragraphs", []):
            text = clean_text(str(item.get("text", "")), self.ctx.nonverbal)
            if len(text.split()) < 3:
                continue
            emotion = allowed.get(str(item.get("emotion", "neutral")).strip().lower(), "neutral")
            try:
                intensity = float(item.get("intensity", 0.5))
            except (TypeError, ValueError):
                intensity = 0.5
            paragraphs.append(Paragraph(text=text, emotion=emotion, intensity=min(1.0, max(0.0, intensity))))
        if not paragraphs:
            raise ValueError("no usable paragraphs in reply")
        return Segment(index=index, beat=str(data.get("beat", "")).strip(), focus=focus, drift=drift,
                       paragraphs=paragraphs)

    def _repeated_text(self, seg: Segment) -> str | None:
        previous = list(self.memory.recent)
        for p in seg.paragraphs:
            for old in previous:
                if similarity(p.text, old) >= self.repeat_threshold:
                    return p.text
            previous.append(p.text)
        return None

    def _fold_memory(self) -> None:
        old = self.memory.overflow()
        if not old:
            return
        messages = [{"role": "user", "content": prompts.summary_request(self.ctx, self.memory, old)}]
        try:
            data = parse_json(self.llm.chat(messages, schema=prompts.SUMMARY_SCHEMA, temperature=0.3))
            summary = str(data.get("summary", "")).strip() or self.memory.summary
            facts = [str(f) for f in data.get("new_facts", []) if str(f).strip()]
        except (LLMError, AttributeError) as exc:
            log.warning("summary failed (%s); keeping previous summary", exc)
            summary, facts = self.memory.summary, []
        self.memory.fold(summary, facts, folded=len(old))

    def next_segment(self) -> Segment:
        index = len(self.segments) + 1
        drift = self.ctx.drift_at(self.minutes_written)
        seg = self._ask_segment(index, drift, self._focus_for(index))
        append_segment(self.script_path, seg)
        self.segments.append(seg)
        self.memory.add([p.text for p in seg.paragraphs], seg.beat)
        self._fold_memory()
        self._save_state()
        return seg

    def generate(self, max_segments: int | None = None) -> Iterator[Segment]:
        """Yield new segments until total_minutes is reached, `max_segments` are written, or forever."""
        produced = 0
        while not self.done() and (max_segments is None or produced < max_segments):
            yield self.next_segment()
            produced += 1
