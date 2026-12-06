import csv
import json

from conftest import EXAMPLE

from monologos.cli import main


def test_cli_script_render_run(tmp_path, capsys):
    out = tmp_path / "out"
    base = [str(EXAMPLE), "--out", str(out)]
    assert main(["script", *base, "--llm-provider", "fake", "--segments", "2"]) == 0
    assert main(["render", *base, "--tts", "dummy", "--no-full-take"]) == 0
    assert not (out / "full_take.wav").exists()
    assert main(["run", *base, "--llm-provider", "fake", "--tts", "dummy", "--segments", "1"]) == 0
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["segments"] == 3
    assert (out / "full_take.wav").exists()


def test_cli_time_budget_exports_cleanly(tmp_path):
    out = tmp_path / "out"
    rc = main(["run", str(EXAMPLE), "--out", str(out), "--llm-provider", "fake", "--tts", "dummy",
               "--minutes", "0", "--max-hours", "0.0000001"])
    assert rc == 0 and (out / "manifest.json").exists()


def test_bench_blind_and_score(tmp_path):
    bench = tmp_path / "bench"
    assert main(["bench", str(EXAMPLE), "--tts", "dummy", "--out", str(bench / "a"), "--label", "a"]) == 0
    assert main(["bench", str(EXAMPLE), "--tts", "dummy", "--opt", "tone_hz=330", "--out", str(bench / "b")]) == 0
    metrics = json.loads((bench / "a" / "metrics.json").read_text())
    assert metrics["paragraphs"] and metrics["rtf"] is not None
    assert main(["blind", str(bench), "--seed", "1"]) == 0
    blind = bench / "blind"
    clips = sorted(blind.glob("clip_*.wav"))
    assert len(clips) == 2 * len(metrics["paragraphs"])
    sheet = blind / "scoring_sheet.csv"
    rows = list(csv.DictReader(sheet.open()))
    for r in rows:
        r["emotion_1to5"], r["naturalness_1to5"] = "4", "3"
    with sheet.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    assert main(["score", str(blind)]) == 0
