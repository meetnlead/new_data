import json

from monologos.llm.base import parse_json
from monologos.llm.fake import FakeLLM
from monologos.script.generator import ScriptGenerator, clean_text, similarity
from monologos.script.models import read_script


def test_generates_until_total_minutes(ctx, tmp_path):
    gen = ScriptGenerator(ctx, FakeLLM(), tmp_path)
    segs = list(gen.generate())
    assert segs and gen.minutes_written >= ctx.total_minutes
    assert [s.index for s in segs] == list(range(1, len(segs) + 1))
    assert all(p.emotion in ctx.emotions for s in segs for p in s.paragraphs)
    assert len(read_script(tmp_path / "script.jsonl")) == len(segs)
    assert (tmp_path / "script.md").exists()


def test_endless_mode_respects_max_segments(ctx, tmp_path):
    ctx.total_minutes = None
    gen = ScriptGenerator(ctx, FakeLLM(), tmp_path)
    assert len(list(gen.generate(max_segments=7))) == 7
    assert not gen.done()


def test_resume_continues_numbering_and_memory(ctx, tmp_path):
    ctx.total_minutes = None
    gen = ScriptGenerator(ctx, FakeLLM(), tmp_path)
    list(gen.generate(max_segments=3))
    summary = gen.memory.summary
    gen2 = ScriptGenerator(ctx, FakeLLM(), tmp_path)
    assert len(gen2.segments) == 3 and gen2.memory.summary == summary
    seg = gen2.next_segment()
    assert seg.index == 4


def test_drift_increases_and_reaches_prompt(ctx, tmp_path):
    ctx.total_minutes = 20
    ctx.drift.start, ctx.drift.end, ctx.drift.over_minutes = 0.0, 0.9, 10
    llm = FakeLLM()
    gen = ScriptGenerator(ctx, llm, tmp_path)
    segs = list(gen.generate())
    drifts = [s.drift for s in segs]
    assert drifts == sorted(drifts) and drifts[0] == 0.0 and drifts[-1] == 0.9
    last_segment_prompt = [m for m in llm.requests if "Write segment" in m[-1]["content"]][-1][-1]["content"]
    assert "dissolving" in last_segment_prompt


def test_memory_window_is_bounded_and_summarised(ctx, tmp_path):
    ctx.total_minutes = None
    gen = ScriptGenerator(ctx, FakeLLM(), tmp_path)
    list(gen.generate(max_segments=6))
    assert len(gen.memory.recent) <= gen.memory.window
    assert gen.memory.summary.startswith("Summary")
    assert gen.memory.canon


def test_focus_rotates_through_narrative_elements(ctx, tmp_path):
    ctx.total_minutes = None
    gen = ScriptGenerator(ctx, FakeLLM(), tmp_path)
    segs = list(gen.generate(max_segments=len(ctx.narrative_elements) + 1))
    assert [s.focus for s in segs[:-1]] == ctx.narrative_elements
    assert segs[-1].focus == ctx.narrative_elements[0]


class RepeatingLLM(FakeLLM):
    """Returns the same segment twice, then delegates to FakeLLM."""

    def __init__(self):
        super().__init__()
        self.fixed = None

    def chat(self, messages, *, schema=None, temperature=None):
        reply = super().chat(messages, schema=schema, temperature=temperature)
        if "paragraphs" in (schema or {}).get("properties", {}):
            seg_calls = sum(1 for m in self.requests if "Write segment" in m[-1]["content"])
            if seg_calls <= 2:
                self.fixed = self.fixed or reply
                return self.fixed
        return reply


def test_repeated_segment_is_retried(ctx, tmp_path):
    ctx.total_minutes = None
    llm = RepeatingLLM()
    gen = ScriptGenerator(ctx, llm, tmp_path)
    s1 = gen.next_segment()
    s2 = gen.next_segment()
    assert s1.paragraphs[0].text != s2.paragraphs[0].text
    assert "IMPORTANT" in llm.requests[-1][-1]["content"] or any(
        "IMPORTANT" in r[-1]["content"] for r in llm.requests)


def test_clean_text():
    assert clean_text("I wait. [sighs] *looks away* The sea.", nonverbal=False) == "I wait. The sea."
    assert clean_text("I wait. [Sighs] The sea.", nonverbal=True) == "I wait. [sighs] The sea."
    assert clean_text("It was *really* cold.", nonverbal=False) == "It was really cold."
    assert clean_text("## Heading _x_", nonverbal=False) == "Heading x"


def test_similarity():
    assert similarity("the lamp must never go out tonight", "the lamp must never go out tonight") == 1.0
    assert similarity("the lamp must never go out", "a ship sank far from the rocks") == 0.0


def test_parse_json_tolerates_fences_and_prose():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Sure! Here it is: {"a": [1, 2]} hope it helps') == {"a": [1, 2]}
    assert json.dumps(parse_json("[1]")) == "[1]"
