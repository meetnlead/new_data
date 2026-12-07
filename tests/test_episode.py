import json

import soundfile as sf

from monologos.context import Episode
from monologos.llm.fake import FakeLLM
from monologos.render.renderer import Renderer
from monologos.script.generator import ScriptGenerator
from monologos.tts import get_backend


def _episode(ctx):
    ctx.total_minutes = None
    ctx.segment_words = 140
    ctx.episode = Episode.model_validate({
        "premise": "A keeper and a ship that never arrives.",
        "audio_minutes": 3,  # 3 min * 140 wpm / 140 words = 3 segments per audio
        "registers": ["operations", "feelings"],
        "acts": [
            {"title": "Storm", "mission_time": "night 1", "audios": [
                {"title": "Lamp", "premise": "The lamp flickers.", "elements": ["a wick", "oil"],
                 "ending": "The flame steadies."},
                {"title": "Knocks", "premise": "Someone knocks.", "ending": "Nobody is there."}]},
            {"title": "Calm", "audios": [{"title": "Dawn", "premise": "The sea goes flat.", "ending": "Sunrise."}]},
        ],
    })
    return ctx


def test_episode_plan_drives_segments_and_stops(ctx, tmp_path):
    ctx = _episode(ctx)
    llm = FakeLLM()
    gen = ScriptGenerator(ctx, llm, tmp_path)
    assert ctx.segments_per_audio == 3 and gen.planned_segments == 9
    segs = list(gen.generate())
    assert len(segs) == 9  # stops at the end of the plan even with total_minutes = None
    assert [s.audio for s in segs] == [1, 1, 1, 2, 2, 2, 3, 3, 3]
    assert [s.act for s in segs] == [1, 1, 1, 1, 1, 1, 2, 2, 2]
    assert segs[0].stage == "frame" and segs[2].stage == "ending"
    # Each audio gets a beat outline first; every segment tells only its own beat.
    outlines = json.loads((tmp_path / "outlines.json").read_text())
    assert sorted(outlines) == ["1", "2", "3"] and all(len(b) == 3 for b in outlines.values())
    assert [s.focus for s in segs[:3]] == outlines["1"]

    requests = [m[-1]["content"] for m in llm.requests if "Write segment" in m[-1]["content"]]
    outline_reqs = [m[-1]["content"] for m in llm.requests if m[-1]["content"].startswith("Plan audio")]
    assert len(outline_reqs) == 3 and "only in the last beat): Nobody is there." in outline_reqs[1]
    assert f"THIS SEGMENT tells this, and only this, in depth and with concrete detail: {outlines['2'][0]}" in requests[3]
    assert "Nobody is there" not in requests[3] and "Nobody is there" not in requests[4]  # ending kept for the end
    assert "first segment of a new audio" in requests[3] and "The flame steadies." in requests[3]
    assert outlines["2"][0] in requests[4] and "ALREADY TOLD" in requests[4]  # earlier beats listed as told
    assert "LAST segment" in requests[5] and "Nobody is there." in requests[5]
    assert "Act 2: Calm" in llm.requests[0][0]["content"] and "never ends" not in llm.requests[0][0]["content"]
    assert "# Audio 02 (act 1)" in (tmp_path / "script.md").read_text()


def test_episode_export_writes_one_take_per_audio(ctx, tmp_path):
    ctx = _episode(ctx)
    gen = ScriptGenerator(ctx, FakeLLM(), tmp_path)
    segs = list(gen.generate(max_segments=4))
    r = Renderer(ctx, get_backend(ctx), tmp_path)
    r.render(segs)
    r.export(full_take=False)  # periodic exports skip the WAVs but still write subtitles and markers
    assert (tmp_path / "audios" / "audio_01.srt").exists() and not (tmp_path / "audios" / "audio_01.wav").exists()
    manifest = r.export()
    assert [t["audio"] for t in manifest["takes"]] == [1, 2]
    assert not (tmp_path / "full_take.wav").exists()
    seg_total = sum(sf.info(str(tmp_path / "segments" / f"{i:04d}.wav")).duration for i in (1, 2, 3))
    take = sf.info(str(tmp_path / "audios" / "audio_01.wav"))
    assert abs(take.duration - (seg_total + 2 * ctx.pauses.segment_ms / 1000)) < 0.01
    assert (tmp_path / "audios" / "audio_02.srt").read_text().startswith("1\n00:00:00,000")
    rows = (tmp_path / "markers.csv").read_text().splitlines()
    assert rows[4].startswith("2,4,frame,00:00:00.000")  # times restart in every take


def test_story_specific_drift_wording(ctx):
    from monologos.script.prompts import drift_instruction

    words = ["lucid", "tired", "worn"]
    assert drift_instruction(0.1, words) == "lucid" and drift_instruction(0.3, words) == "tired"
    assert drift_instruction(0.95, words) == "worn"  # fewer than four levels: the last one holds
    assert "contradictions" in drift_instruction(0.3)


def test_vesper_example_is_a_24_hour_plan():
    from pathlib import Path

    from monologos.context import load_context

    c = load_context(Path(__file__).resolve().parents[1] / "examples" / "vesper" / "vesper.yaml")
    assert len(c.episode.audios()) == 48 and c.segments_per_audio == 12 and c.planned_minutes == 24 * 60
    assert all(audio.ending for _, _, audio in c.episode.audios())
    # Who Dorita is stays unknown: only the rule that forbids saying it may name a relationship.
    story = " ".join([c.topic, c.setting, c.character.persona, c.character.speaking_style, *c.narrative_elements,
                      *(r for r in c.rules if not r.startswith("Never say who Dorita is")),
                      *(f"{a.title} {a.premise} {' '.join(a.elements)} {a.ending}" for _, _, a in c.episode.audios())])
    for word in ("daughter", "Lena", "divorce", "wife", "gymnastics", "competition"):
        assert word.lower() not in story.lower(), word
    assert "never lands" in story


def test_cues_csv_lists_paragraphs_to_design_sounds_for(ctx, tmp_path):
    import csv

    ctx = _episode(ctx)
    ctx.episode.cues = {"sea": ["sea"], "nothing": ["zebra"]}
    gen = ScriptGenerator(ctx, FakeLLM(), tmp_path)
    segs = list(gen.generate(max_segments=4))
    r = Renderer(ctx, get_backend(ctx), tmp_path)
    r.render(segs)
    r.export()
    rows = list(csv.DictReader((tmp_path / "cues.csv").open()))
    assert rows and {row["cue"] for row in rows} == {"sea"}
    assert all("sea" in row["text"].lower() for row in rows)
    assert {row["take"] for row in rows} <= {"audios/audio_01.wav", "audios/audio_02.wav"}
    take2 = [row for row in rows if row["take"] == "audios/audio_02.wav"]
    take2_len = sf.info(str(tmp_path / "audios" / "audio_02.wav")).duration
    assert all(float(row["end_s"]) <= take2_len + 0.01 for row in take2)  # times are relative to the take


def test_retries_reject_short_segments_and_overused_words_are_flagged(ctx, tmp_path):
    from monologos.llm.fake import FakeLLM as Base

    class Short(Base):
        def chat(self, messages, *, schema=None, temperature=None):
            reply = json.loads(super().chat(messages, schema=schema, temperature=temperature))
            if "paragraphs" in (schema or {}).get("properties", {}) and self.calls % 2:
                reply["paragraphs"] = reply["paragraphs"][:1]  # odd calls come back far too short
            self.temperatures = getattr(self, "temperatures", []) + [temperature]
            return json.dumps(reply)

    ctx.total_minutes = None
    ctx.segment_words = 180  # the fake writes ~160 words; a truncated reply has ~40
    llm = Short()
    gen = ScriptGenerator(ctx, llm, tmp_path)
    seg = gen.next_segment()
    assert seg.words >= 135  # the short attempt was rejected
    assert any("previous attempt had only" in m[-1]["content"] for m in llm.requests)
    assert llm.temperatures[1] > llm.temperatures[0]  # the retry explores at a higher temperature

    from monologos.script.models import Paragraph, Segment
    gen.segments = [Segment(index=1, paragraphs=[Paragraph(text="The paper star glows. " * 9)])]
    assert gen.overused_words(2)[:2] == ["paper", "star"] or set(gen.overused_words(2)[:2]) == {"paper", "star"}
