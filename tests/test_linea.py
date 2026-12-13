"""tools/ableton/linea.py against a fake VesperLinea: order of commands, positions, no duplicates, hard stop."""

import json
import socket
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "ableton"))

import linea  # noqa: E402


class FakeLive:
    """Speaks VesperLinea's newline JSON; records commands and grows the track like a real recording would."""

    def __init__(self):
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.port = self.server.getsockname()[1]
        self.commands, self.end, self.recording_from, self.locators = [], 0.0, None, []
        self.fail_locator = False
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                client, _ = self.server.accept()
            except OSError:
                return
            buf = b""
            while True:
                data = client.recv(65536)
                if not data:
                    break
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    cmd = json.loads(line)
                    self.commands.append(cmd["type"])
                    if cmd["type"] == "locator" and self.fail_locator:
                        client.sendall(b'{"status": "error", "message": "the locator did not appear"}\n')
                        continue
                    client.sendall((json.dumps({"status": "success", "result": self._do(cmd)}) + "\n").encode())

    def _do(self, cmd):
        p = cmd["params"]
        if cmd["type"] == "preparar":
            return {"nombre": p["nombre"], "entrada": "Ext. In", "canal": "1", "armada": True, "fin_s": self.end}
        if cmd["type"] == "grabar_desde":
            assert p["segundos"] >= self.end  # never records over what is already there
            self.recording_from = p["segundos"]
            return {"grabando": True}
        if cmd["type"] == "parar":
            self.end = self.recording_from + self.played
            return {}
        if cmd["type"] == "locator":
            self.locators.append((p["segundos"], p["nombre"]))
            return {"creado": True}
        if cmd["type"] == "estado":
            return {"fin_s": self.end}
        raise AssertionError(cmd)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(linea, "PREROLL_S", 0)
    monkeypatch.setattr(linea, "TAIL_S", 0)
    live = FakeLive()
    folder = tmp_path
    (folder / "vesper_s01").mkdir()
    clips = [{"clip": n, "file": f"c{n}.wav", "item": item, "item_label": f"{item} · x", "duration_s": 2.0,
              "version": "v1"} for n, item in [(1, 1), (2, 1), (3, 2)]]
    (folder / "vesper_s01" / "manifest.json").write_text(json.dumps({"clips": clips}))
    played = []

    def play(path, stop=None):
        played.append(path.name if path else "tono")
        live.played = 2.0
        return 2.0

    return folder, live, play, played


def test_records_pending_clips_in_order_with_gaps_and_locators(setup):
    folder, live, play, played = setup
    client = linea.Linea(port=live.port)
    assert linea.run(folder, client, play) == 3
    assert played == ["c1.wav", "c2.wav", "c3.wav"]
    placed = json.loads((folder / "colocados.json").read_text())
    starts = [placed[k]["inicio_s"] for k in ("1", "2", "3")]
    assert starts == [linea.FIRST_S, 3.0 + linea.GAP_S, 6.5 + linea.ITEM_GAP_S]
    assert [name for _, name in live.locators] == ["1 · x", "2 · x"]
    assert live.commands[:3] == ["preparar", "grabar_desde", "parar"]
    # Nothing new: a second run records nothing; a re-rendered clip is recorded again at the end.
    assert linea.run(folder, client, play) == 0
    manifest = json.loads((folder / "vesper_s01" / "manifest.json").read_text())
    manifest["clips"][1]["version"] = "v2"
    (folder / "vesper_s01" / "manifest.json").write_text(json.dumps(manifest))
    assert linea.run(folder, client, play) == 1 and played[-1] == "c2.wav"
    client.close()


def test_line_test_records_a_tone_without_touching_the_state(setup):
    folder, live, play, played = setup
    client = linea.Linea(port=live.port)
    assert linea.run(folder, client, play, test=True) == 1
    assert played == ["tono"] and not (folder / "colocados.json").exists()
    client.close()



def test_lock_skips_an_overlapping_run_without_breaking_it(tmp_path):
    lock_path = tmp_path / "linea.lock"
    with linea.Lock(lock_path) as first:
        assert first is not None
        with linea.Lock(lock_path) as second:
            assert second is None
        assert lock_path.exists()
    assert not lock_path.exists()


def test_detener_cuts_the_clip_stops_live_and_leaves_it_pending(setup):
    folder, live, play, played = setup
    stop = threading.Event()

    def cut_on_second(path, stop_event):
        played.append(path.name)
        live.played = 2.0
        if len(played) == 2:  # Detener pressed while the second clip is sounding
            stop_event.set()
            live.played = 0.7
            raise linea.Stopped()
        return 2.0

    client = linea.Linea(port=live.port)
    assert linea.run(folder, client, cut_on_second, stop=stop) == 1
    assert live.commands[-1] == "parar"  # Live stops recording at once
    assert list(json.loads((folder / "colocados.json").read_text())) == ["1"]
    # The next Iniciar records the cut clip again, in full, after what is on the track.
    played.clear()
    assert linea.run(folder, client, play, stop=threading.Event()) == 2 and played == ["c2.wav", "c3.wav"]
    client.close()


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
    # A panel already answering is left alone.
    busy = socket.socket()
    busy.bind(("127.0.0.1", 0))
    busy.listen(1)
    spawned.clear()
    linea.main(["--dir", str(tmp_path), "--panel", str(busy.getsockname()[1])], spawn=lambda cmd, **kw: spawned.append(cmd))
    assert spawned == []
    busy.close()


def test_a_failed_locator_never_makes_a_clip_play_again(setup):
    folder, live, play, played = setup
    live.fail_locator = True
    client = linea.Linea(port=live.port)
    assert linea.run(folder, client, play) == 3
    assert linea.run(folder, client, play) == 0  # nothing repeats
    assert played == ["c1.wav", "c2.wav", "c3.wav"]
    starts = [v["inicio_s"] for v in json.loads((folder / "colocados.json").read_text()).values()]
    assert starts == sorted(starts) and len(set(starts)) == 3  # each one later on the timeline
    client.close()

