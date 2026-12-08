"""tools/entregar.py: approved clips become WAVs plus a manifest on the audio-entregas branch."""

import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import clip_worker  # noqa: E402
import entregar  # noqa: E402
from monologos.script.models import read_script  # noqa: E402

CLIPS = ROOT / "examples" / "vesper" / "s01" / "clips.jsonl"
ESCALETA = ROOT / "examples" / "vesper" / "s01" / "escaleta.md"


def test_clip_file_matches_the_worker():
    for seg in read_script(CLIPS):
        assert entregar.clip_file("vesper_s01", seg) == clip_worker.clip_file("vesper_s01", seg)


def test_outline_item_is_the_last_row_at_or_before_the_clip():
    outline = entregar.read_outline(ESCALETA)
    assert len(outline) == 53 and outline[14][:2] == (15, "069:40")
    assert entregar.outline_item(outline, "069:40")[0] == 15
    assert entregar.outline_item(outline, "063:03")[0] == 14
    assert entregar.outline_item(outline, "000:00")[0] == 1


def test_parse_clips_ranges():
    assert entregar.parse_clips(["1-3", "5", "3"]) == [1, 2, 3, 5]


def _fake_renders(out: Path, numbers):
    out.mkdir(parents=True)
    segs = {s.index: s for s in read_script(CLIPS)}
    for n in numbers:
        sf.write(out / entregar.clip_file("vesper_s01", segs[n]), np.full(4800 * n, 0.01 * n, "float32"), 48000,
                 subtype="PCM_24")


def test_deliver_writes_wavs_manifest_and_pc_scripts(tmp_path):
    out, tree = tmp_path / "out", tmp_path / "tree"
    _fake_renders(out, [31, 32])
    entries = entregar.deliver([31, 32], CLIPS, ESCALETA, out, "vesper_s01", tree=tree)
    manifest = json.loads((tree / "vesper_s01" / "manifest.json").read_text(encoding="utf-8"))
    assert [c["clip"] for c in manifest["clips"]] == [31, 32] and entries[1]["item"] == 15
    assert manifest["clips"][1]["item_label"] == "15 · 069:40 reflexión"
    assert manifest["clips"][1]["duration_s"] == 3.2
    for rel in entregar.PC_FILES:
        assert (tree / rel).exists(), rel
    # Delivering again keeps one entry per clip; a re-rendered take gets a new version.
    first = manifest["clips"][1]["version"]
    _fake = read_script(CLIPS)[31]
    sf.write(out / entregar.clip_file("vesper_s01", _fake), np.zeros(4800, "float32"), 48000, subtype="PCM_24")
    entregar.deliver([32], CLIPS, ESCALETA, out, "vesper_s01", tree=tree)
    manifest = json.loads((tree / "vesper_s01" / "manifest.json").read_text(encoding="utf-8"))
    assert [c["clip"] for c in manifest["clips"]] == [31, 32] and manifest["clips"][1]["version"] != first


def test_emission_switch_file(tmp_path):
    path = entregar.set_emission(True, tree=tmp_path)
    assert json.loads(path.read_text()) == {"emitir": True}
    entregar.set_emission(False, tree=tmp_path)
    assert json.loads(path.read_text()) == {"emitir": False}
