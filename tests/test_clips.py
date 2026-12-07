"""Short-chronicle sessions: clips.jsonl is a script of one-segment clips, voiced one at a time."""

import json
import re
import sys
from pathlib import Path

from monologos.cli import main
from monologos.render.renderer import Renderer
from monologos.script.models import read_script
from monologos.tts import get_backend

ROOT = Path(__file__).resolve().parents[1]
CLIPS = ROOT / "examples" / "vesper" / "s01" / "clips.jsonl"
KIN = re.compile(r"\b(daughter|wife|sister|mother|friend|partner|girlfriend|niece|mom|dad)\b", re.I)


def _clips() -> list[dict]:
    return [json.loads(line) for line in CLIPS.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_session_clips_load_as_segments_in_time_order():
    segs = read_script(CLIPS)
    assert segs and [s.index for s in segs] == list(range(1, len(segs) + 1))
    mets = [tuple(int(x) for x in s.met.split(":")) for s in segs]
    assert mets == sorted(mets) and len(set(mets)) == len(mets)
    for clip in _clips():
        text = " ".join(p["text"] for p in clip["paragraphs"])
        assert 8 <= len(text.split()) <= 200, clip["index"]  # a few seconds to 1.5 min of voice
        assert "!" not in text and not re.search(r"\d", text), clip["index"]  # numbers spelled out
        assert not KIN.search(text), clip["index"]  # Dorita's identity stays unknown


def test_one_clip_renders_alone_and_seed_override_gives_another_take(ctx, tmp_path):
    seg = read_script(CLIPS)[0]
    wav = Renderer(ctx, get_backend(ctx), tmp_path).render_segment(seg)
    assert wav.exists() and json.loads(wav.with_suffix(".json").read_text())["duration_s"] > 0
    ctx.seed += 1
    assert not Renderer(ctx, get_backend(ctx), tmp_path).is_rendered(seg)  # new seed -> new take


def test_kaggle_clip_notebook_embeds_the_clip(capsys, monkeypatch):
    sys.path.insert(0, str(ROOT / "tools"))
    import kaggle_clip

    monkeypatch.setattr(sys, "argv", ["kaggle_clip.py", "--clips", str(CLIPS), "--n", "1"])
    kaggle_clip.main()
    body = json.loads(capsys.readouterr().out)
    nb = json.loads(body["text"])
    src = "".join(c["source"] for c in nb["cells"] if c["cell_type"] == "code")
    assert body["machineShape"] == "NvidiaTeslaP100"
    assert _clips()[0]["paragraphs"][0]["text"][:30] in src
    assert "vesper_s01_c01_00040" in src and "--seed" in src


def test_render_cli_accepts_seed(ctx, tmp_path):
    out = tmp_path / "take"
    out.mkdir()
    (out / "script.jsonl").write_text(CLIPS.read_text(encoding="utf-8").splitlines()[0] + "\n")
    ctx_file = ROOT / "examples" / "lighthouse.yaml"
    assert main(["render", str(ctx_file), "--out", str(out), "--tts", "dummy", "--seed", "7", "--no-full-take"]) == 0
    assert (out / "segments" / "0001.wav").exists()
