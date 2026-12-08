"""tools/ableton/linea.py against a fake VesperLinea: order of commands, positions, no duplicates."""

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
    (folder / "emision.json").write_text(json.dumps({"emitir": True}))
    played = []

    def play(path):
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


def test_exits_quietly_when_live_is_closed(setup):
    folder, _, _, _ = setup
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    assert linea.main(["--dir", str(folder), "--puerto", str(free)]) == 0
    assert "Live no responde" in (folder / "vesper_sync.log").read_text(encoding="utf-8")
    assert not (folder / "linea.lock").exists()


def test_lock_skips_an_overlapping_run_without_breaking_it(tmp_path):
    lock_path = tmp_path / "linea.lock"
    with linea.Lock(lock_path) as first:
        assert first is not None
        with linea.Lock(lock_path) as second:
            assert second is None
        assert lock_path.exists()
    assert not lock_path.exists()


def test_nothing_plays_unless_the_chat_switched_emission_on(setup):
    folder, live, play, played = setup
    (folder / "emision.json").unlink()
    assert linea.main(["--dir", str(folder), "--puerto", str(live.port)]) == 0
    assert played == [] and live.commands == []  # not even a connection to Live
    (folder / "emision.json").write_text("{broken")
    assert linea.emission_on(folder) is False


def test_detener_stops_before_the_next_clip(setup):
    folder, live, play, played = setup

    def refresh(f):  # the chat says "detente" while the first clip is playing
        if played:
            (f / "emision.json").write_text(json.dumps({"emitir": False}))

    client = linea.Linea(port=live.port)
    assert linea.run(folder, client, play, refresh=refresh) == 1
    assert played == ["c1.wav"] and list(json.loads((folder / "colocados.json").read_text())) == ["1"]
    client.close()
