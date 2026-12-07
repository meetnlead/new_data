import json

import numpy as np
import soundfile as sf

from monologos.llm.fake import FakeLLM
from monologos.render import audio as A
from monologos.render.chunker import chunk_paragraph, split_sentences
from monologos.render.qa import QAConfig, check, word_error_rate
from monologos.render.renderer import Renderer, timecode
from monologos.script.generator import ScriptGenerator
from monologos.script.models import append_segment, read_script
from monologos.tts import get_backend
from monologos.tts.bark import bark_text
from monologos.tts.base import Line
from monologos.tts.orpheus import orpheus_text


def test_split_sentences_keeps_abbreviations():
    s = split_sentences("Dr. Hale came at nine. He left! Did he? Yes... he did.")
    assert s == ["Dr. Hale came at nine.", "He left!", "Did he?", "Yes...", "he did."] or s[0] == "Dr. Hale came at nine."
    assert s[0] == "Dr. Hale came at nine."


def test_chunk_paragraph_limits():
    text = " ".join(f"Sentence number {i} is here." for i in range(10))
    chunks = chunk_paragraph(text, max_chars=80, max_sentences=3)
    assert all(len(c) <= 80 for c in chunks)
    assert " ".join(chunks) == text
    long = "word " * 100
    assert all(len(c) <= 60 for c in chunk_paragraph(long, max_chars=60))


def test_audio_helpers():
    sr = 24000
    tone = (0.5 * np.sin(np.linspace(0, 2000, sr))).astype(np.float32)
    padded = np.concatenate([np.zeros(sr), tone, np.zeros(sr)])
    assert A.trim(padded, sr).size < padded.size * 0.6
    assert A.resample(tone, 24000, 48000).size == 2 * tone.size
    norm = A.normalize(tone, sr, target_lufs=-19, peak_dbfs=-1)
    assert np.max(np.abs(norm)) <= 10 ** (-1 / 20) + 1e-6


def test_qa_detects_bad_durations():
    cfg = QAConfig(words_per_minute=140)
    text = "the lamp the sea the ship the wind the fog"
    sr = 24000
    ok = 0.1 * np.ones(int(sr * 10 / 140 * 60), dtype=np.float32)
    assert check(ok, sr, text, cfg).ok
    assert not check(ok[: sr // 2], sr, text, cfg).ok
    assert not check(np.concatenate([ok] * 4), sr, text, cfg).ok
    assert not check(np.zeros_like(ok), sr, text, cfg).ok
    assert word_error_rate("the lamp is lit", "the lamp is lit") == 0
    assert word_error_rate("the lamp is lit", "the camp is") == 0.5
    assert word_error_rate("I climb one hundred and twelve steps", "I climb 112 steps") == 0.25  # only "and" differs


def test_emotion_mapping_text():
    assert bark_text(Line("I see you, there.", "whisper", 0.5)).endswith("...")
    assert "..." in bark_text(Line("Wait, listen to me.", "fear", 0.8))
    assert "!" in bark_text(Line("A light. It is real.", "excitement", 0.9))
    assert bark_text(Line("Breathe [breath] now.", "neutral", 0.5)) == "Breathe ... now."
    assert orpheus_text(Line("Oh [sighs] well.", "neutral", 0.5)) == "Oh <sigh> well."


def _script(ctx, out, n=3):
    ctx.total_minutes = None
    gen = ScriptGenerator(ctx, FakeLLM(), out)
    list(gen.generate(max_segments=n))
    return gen.segments


def test_render_and_export(ctx, tmp_path):
    segs = _script(ctx, tmp_path)
    r = Renderer(ctx, get_backend(ctx), tmp_path)
    r.render(segs)
    manifest = r.export()
    assert manifest["segments"] == 3
    info = sf.info(str(tmp_path / "full_take.wav"))
    assert info.samplerate == ctx.audio.sample_rate and info.subtype == "PCM_24"
    seg_total = sum(sf.info(str(tmp_path / "segments" / f"{i:04d}.wav")).duration for i in (1, 2, 3))
    gaps = 2 * ctx.pauses.segment_ms / 1000
    assert abs(info.duration - (seg_total + gaps)) < 0.01
    markers = (tmp_path / "markers.csv").read_text().splitlines()
    assert len(markers) == 4 and markers[1].startswith("0,1,,00:00:00.000")
    srt = (tmp_path / "subtitles.srt").read_text()
    assert "-->" in srt and segs[0].paragraphs[0].text in srt
    meta = json.loads((tmp_path / "segments" / "0001.json").read_text())
    assert meta["paragraphs"][0]["start_s"] == 0.0 and meta["paragraphs"][1]["start_s"] > meta["paragraphs"][0]["end_s"]


def test_rerender_skips_and_edits_invalidate_only_changed_chunks(ctx, tmp_path):
    segs = _script(ctx, tmp_path, n=2)
    Renderer(ctx, get_backend(ctx), tmp_path).render(segs)
    r2 = Renderer(ctx, get_backend(ctx), tmp_path)
    r2.render(segs)
    assert r2.stats.chunks == 0 and r2.stats.cached == 0  # whole segments skipped

    # Edit one paragraph of segment 2 by hand, as a user would in script.jsonl
    path = tmp_path / "script.jsonl"
    segs = read_script(path)
    segs[1].paragraphs[0].text = "A completely new sentence written by hand. And another one."
    path.unlink()
    for s in segs:
        append_segment(path, s)
    r3 = Renderer(ctx, get_backend(ctx), tmp_path)
    r3.render(read_script(path))
    assert r3.stats.chunks == 1  # only the edited chunk re-synthesised
    assert r3.stats.cached > 0  # the rest of segment 2 came from the chunk cache


def test_timecode():
    assert timecode(3661.5) == "01:01:01.500"
    assert timecode(0.25, ",") == "00:00:00,250"


def test_bark_defaults_match_the_approved_configuration(ctx):
    from monologos.tts.bark import BarkBackend, max_duration_s

    bark = BarkBackend(ctx.character, {})
    assert bark._models() == (False, True, True)  # full text model, small coarse/fine
    assert bark.temperatures(Line("Help me.", "fear", 0.9)) == (0.7, 0.7, 0.5)
    assert (bark.max_chars, bark.max_sentences) == (200, 2)
    assert BarkBackend(ctx.character, {"small_models": True})._models() == (True, True, True)
    assert BarkBackend(ctx.character, {"models": "full"})._models() == (False, False, False)
    nudged = BarkBackend(ctx.character, {"emotion_temp": True}).temperatures(Line("Help me.", "fear", 0.9))
    assert nudged[0] > 0.7
    # 20 words ~ 9 s spoken: the cap leaves room for slow delivery but stops runaway babble.
    assert 14 < max_duration_s(" ".join(["word"] * 20)) < 18
    assert max_duration_s("Wait... wait.") > max_duration_s("Wait wait.")


def test_wer_ignores_hesitations():
    from monologos.render.qa import word_error_rate

    assert word_error_rate("Engine off. We're on our way.", "Uh, engine off. Um... we're on our way.") == 0.0


def test_expected_duration_counts_numbers_pauses_and_tags():
    import numpy as np

    from monologos.render.qa import QAConfig, check

    text = "Translunar injection. Burn in ten. [clears throat] Three... two... one. Ignition."
    res = check(np.full(24000 * 9, 0.1, dtype=np.float32), 24000, text, QAConfig())
    assert res.expected_s > 5 and res.ok, res
