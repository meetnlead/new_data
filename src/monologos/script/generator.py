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
_STOPWORDS = set("""the and that this with from have there their what when which while were been into your
about would could should still just like then them they than only over very more some will even back here
again because through before after where every those these other being down each such much also around
dorita""".split())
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
        self.outline_path = self.out_dir / "outlines.json"  # one beat list per audio; hand-editable
        self.repeat_threshold = repeat_threshold
        self.max_attempts = max_attempts
        self.segments: list[Segment] = read_script(self.script_path)
        self.memory = self._load_memory()
        self.outlines: dict[str, list[str]] = (
            json.loads(self.outline_path.read_text(encoding="utf-8")) if self.outline_path.exists() else {})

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

    @property
    def planned_segments(self) -> int | None:
        ep = self.ctx.episode
        return len(ep.audios()) * self.ctx.segments_per_audio if ep and ep.audios() else None

    def done(self) -> bool:
        total = self.ctx.total_minutes
        planned = self.planned_segments
        return ((total is not None and self.minutes_written >= total)
                or (planned is not None and len(self.segments) >= planned))

    def plan_position(self, index: int) -> prompts.PlanPosition | None:
        """Where segment `index` (1-based) falls in the episode plan."""
        ep = self.ctx.episode
        audios = ep.audios() if ep else []
        if not audios:
            return None
        spa = self.ctx.segments_per_audio
        a_idx = min((index - 1) // spa, len(audios) - 1)
        pos = (index - 1) % spa if (index - 1) // spa < len(audios) else spa - 1
        act_no, act, audio = audios[a_idx]
        stage = ep.arc[min(len(ep.arc) - 1, pos * len(ep.arc) // spa)] if ep.arc else ""
        if ep.arc and pos == spa - 1:
            stage = ep.arc[-1]  # the last segment always carries the ending
        register = ep.registers[(index - 1) % len(ep.registers)] if ep.registers else ""
        beats = self.outlines.get(str(a_idx + 1), [])
        beat = beats[pos] if pos < len(beats) else ""
        if beat:
            register = ""  # the outline already chose the register of each beat
        return prompts.PlanPosition(act_no=act_no, act=act, audio_no=a_idx + 1, total_audios=len(audios), audio=audio,
                                    previous=audios[a_idx - 1][2] if a_idx else None, segment_no=pos + 1,
                                    segments=spa, stage=stage, register=register, beat=beat,
                                    covered=tuple(beats[:pos]), next_beat=beats[pos + 1] if pos + 1 < len(beats) else "")

    def ensure_outline(self, index: int) -> None:
        """Ask the LLM for the beat sheet of the audio that segment `index` opens, once per audio."""
        plan = self.plan_position(index)
        if plan is None or len(self.outlines.get(str(plan.audio_no), [])) == plan.segments:
            return
        messages = [{"role": "system", "content": prompts.system_prompt(self.ctx)},
                    {"role": "user", "content": prompts.outline_request(self.ctx, plan, self.memory)}]
        beats: list[str] = []
        for attempt in range(self.max_attempts):
            try:
                data = parse_json(self.llm.chat(messages, schema=prompts.outline_schema(plan.segments),
                                                temperature=self.ctx.llm.temperature))
                beats = [clean_text(str(b), False) for b in data.get("beats", []) if str(b).strip()]
            except (LLMError, ValueError, TypeError, AttributeError) as exc:
                log.warning("outline for audio %d attempt %d failed (%s)", plan.audio_no, attempt + 1, exc)
                continue
            if len(beats) >= plan.segments:
                break
            log.warning("outline for audio %d has %d beats, need %d", plan.audio_no, len(beats), plan.segments)
        if len(beats) < plan.segments:
            log.warning("no usable outline for audio %d; segments will follow the arc stages only", plan.audio_no)
            return
        self.outlines[str(plan.audio_no)] = beats[: plan.segments]
        dump_json(self.outline_path, self.outlines)
        log.info("outline for audio %d:\n%s", plan.audio_no,
                 "\n".join(f"  {i + 1}. {b}" for i, b in enumerate(self.outlines[str(plan.audio_no)])))

    def overused_words(self, index: int, limit: int = 8, top: int = 6) -> list[str]:
        """Content words repeated too often in the current audio (or recent segments without a plan)."""
        plan = self.plan_position(index)
        if plan:
            segs = [s for s in self.segments if s.audio == plan.audio_no]
        else:
            segs = self.segments[-6:]
        counts: dict[str, int] = {}
        for seg in segs:
            for p in seg.paragraphs:
                for w in re.findall(r"[a-z']{4,}", p.text.lower()):
                    if w not in _STOPWORDS:
                        counts[w] = counts.get(w, 0) + 1
        ranked = sorted((c, w) for w, c in counts.items() if c >= limit)
        return [w for _, w in reversed(ranked)][:top]

    # ---- generation --------------------------------------------------------------------------
    def _focus_for(self, index: int) -> str:
        plan = self.plan_position(index)
        if plan and plan.audio.elements:
            els = plan.audio.elements  # spread the audio's own details across its segments, in order
            return els[min(len(els) - 1, (plan.segment_no - 1) * len(els) // plan.segments)]
        els = self.ctx.narrative_elements
        return els[(index - 1) % len(els)] if els else ""

    def _ask_segment(self, index: int, drift: float, focus: str) -> Segment:
        schema = prompts.segment_schema(self.ctx)
        base_temperature = min(1.3, self.ctx.llm.temperature + 0.4 * drift)
        avoid, too_short = "", 0
        last_error: Exception | None = None
        candidates: list[tuple[int, int, Segment]] = []  # (problems, -words, segment)
        overused = self.overused_words(index)
        plan = self.plan_position(index)
        min_words = round(self.ctx.segment_words * 0.75)
        for attempt in range(self.max_attempts):
            temperature = min(1.3, base_temperature + 0.15 * attempt)  # retries explore further
            messages = [
                {"role": "system", "content": prompts.system_prompt(self.ctx)},
                {"role": "user", "content": prompts.segment_request(
                    self.ctx, self.memory, index=index, drift=drift, focus=focus, avoid=avoid, plan=plan,
                    overused=overused, too_short=too_short)},
            ]
            try:
                data = parse_json(self.llm.chat(messages, schema=schema, temperature=temperature))
                seg = self._to_segment(data, index, drift, focus)
            except (LLMError, ValidationError, ValueError, TypeError) as exc:
                last_error = exc
                log.warning("segment %d attempt %d: bad reply (%s)", index, attempt + 1, exc)
                continue
            repeated = self._repeated_text(seg)
            short = seg.words < min_words
            candidates.append((int(repeated is not None) + int(short), -seg.words, seg))
            if repeated is None and not short:
                return seg
            if repeated is not None:
                avoid = repeated[:200]
                log.info("segment %d attempt %d repeats earlier text; retrying", index, attempt + 1)
            if short:
                too_short = seg.words
                log.info("segment %d attempt %d too short (%d words); retrying", index, attempt + 1, seg.words)
        if candidates:  # accept the least bad attempt rather than stall an endless run
            return min(candidates, key=lambda c: (c[0], c[1]))[2]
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
        plan = self.plan_position(index)
        if plan and plan.beat:
            focus = plan.beat
        return Segment(index=index, beat=str(data.get("beat", "")).strip(), focus=focus, drift=drift,
                       act=plan.act_no if plan else 0, audio=plan.audio_no if plan else 0,
                       stage=plan.stage.split(":")[0] if plan else "", paragraphs=paragraphs)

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
        self.ensure_outline(index)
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
