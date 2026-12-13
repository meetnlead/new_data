"""tools/ableton/linea.py: transmissions go into the cable one after another; Ableton records all the time."""

import json
import socket
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "ableton"))

import linea  # noqa: E402


def make_story(folder: Path, series: str = "umbral", n: int = 3) -> Path:
    (folder / series).mkdir(parents=True)
    clips = [{"clip": k, "file": f"c{k}.wav", "item_label": f"{k:03d}", "duration_s": 2.0, "version": "v1"}
             for k in range(1, n + 1)]
    (folder / series / "manifest.json").write_text(json.dumps({"serie": series, "clips": clips}))
    if series != "vesper_s01":
        (folder / "serie.json").write_text(json.dumps({"activa": series}))
    return folder


@pytest.fixture
def played():
    return []


@pytest.fixture
def play(played):
    def _play(path, stop=None):
        played.append(path.name if path else "tono")
        return 2.0
    return _play


def test_streams_pending_transmissions_in_order_once(tmp_path, play, played):
    make_story(tmp_path)
    assert linea.stream(tmp_path, play, gap_s=0) == 3
    assert played == ["c1.wav", "c2.wav", "c3.wav"]
    assert linea.stream(tmp_path, play, gap_s=0) == 0  # nothing repeats
    placed = json.loads((tmp_path / "colocados_umbral.json").read_text())
    assert list(placed) == ["1", "2", "3"] and all("emitido" in v for v in placed.values())
    # A re-rendered transmission (new version) sounds again.
    m = json.loads((tmp_path / "umbral" / "manifest.json").read_text())
    m["clips"][1]["version"] = "v2"
    (tmp_path / "umbral" / "manifest.json").write_text(json.dumps(m))
    assert linea.stream(tmp_path, play, gap_s=0) == 1 and played[-1] == "c2.wav"


def test_active_story_and_vesper_default(tmp_path):
    assert linea.active(tmp_path)[0] == "vesper_s01"
    assert linea.active(tmp_path)[2].name == "colocados.json"
    make_story(tmp_path)
    name, manifest, placed = linea.active(tmp_path)
    assert name == "umbral" and manifest == tmp_path / "umbral" / "manifest.json"
    assert placed.name == "colocados_umbral.json"


def test_detener_cuts_and_the_cut_transmission_plays_whole_next_time(tmp_path, played):
    make_story(tmp_path)
    stop = threading.Event()

    def cut_on_second(path, stop_event):
        played.append(path.name)
        if len(played) == 2:
            stop_event.set()
            raise linea.Stopped()
        return 2.0

    assert linea.stream(tmp_path, cut_on_second, stop=stop, gap_s=0) == 1
    assert list(json.loads((tmp_path / "colocados_umbral.json").read_text())) == ["1"]
    played.clear()
    assert linea.stream(tmp_path, lambda p, s=None: played.append(p.name), gap_s=0) == 2
    assert played == ["c2.wav", "c3.wav"]


def test_command_line_only_keeps_the_panel_alive(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    (tmp_path / "Desktop").mkdir()
    spawned = []
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    assert linea.main(["--dir", str(tmp_path), "--panel", str(free)], spawn=lambda cmd, **kw: spawned.append(cmd)) == 0
    assert len(spawned) == 1 and any(a.endswith("panel.py") for a in spawned[0])
    assert "127.0.0.1:%d" % free in (tmp_path / "Desktop" / "Vesper.url").read_text()
    busy = socket.socket()
    busy.bind(("127.0.0.1", 0))
    busy.listen(1)
    spawned.clear()
    linea.main(["--dir", str(tmp_path), "--panel", str(busy.getsockname()[1])], spawn=lambda cmd, **kw: spawned.append(cmd))
    assert spawned == []
    busy.close()


def test_lock_skips_an_overlapping_run_without_breaking_it(tmp_path):
    lock_path = tmp_path / "linea.lock"
    with linea.Lock(lock_path) as first:
        assert first is not None
        with linea.Lock(lock_path) as second:
            assert second is None
        assert lock_path.exists()
    assert not lock_path.exists()
