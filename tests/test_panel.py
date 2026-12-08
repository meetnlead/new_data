"""tools/ableton/panel.py: the local panel's Iniciar/Detener drive the manager; only its own page may press them."""

import http.client
import json
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "ableton"))

import linea  # noqa: E402
import panel  # noqa: E402
from test_linea import FakeLive  # noqa: E402


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setattr(linea, "PREROLL_S", 0)
    monkeypatch.setattr(linea, "TAIL_S", 0)
    live = FakeLive()
    (tmp_path / "vesper_s01").mkdir()
    clips = [{"clip": n, "file": f"c{n}.wav", "item": 1, "item_label": "1 · x", "duration_s": 2.0, "version": "v1"}
             for n in (1, 2, 3)]
    (tmp_path / "vesper_s01" / "manifest.json").write_text(json.dumps({"clips": clips}))
    played, hold = [], {"clip": None}

    def play(path, stop):
        played.append(path.name)
        live.played = 2.0
        if path.name == hold["clip"]:  # a long clip: sounds until Detener
            while not stop.is_set():
                time.sleep(0.01)
            raise linea.Stopped()
        return 2.0

    manager = panel.Manager(tmp_path, connect=lambda: linea.Linea(port=live.port), player_factory=lambda d: play,
                            refresh=lambda f: None, interval=0.05)
    port = _free_port()
    server = panel.serve(manager, port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield tmp_path, port, manager, live, played, hold
    manager.halt()
    server.shutdown()


def _req(port, method, path, origin="same"):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {}
    if origin == "same":
        headers["Origin"] = f"http://127.0.0.1:{port}"
    elif origin:
        headers["Origin"] = origin
    conn.request(method, path, headers=headers)
    r = conn.getresponse()
    body = r.read()
    conn.close()
    return r.status, body


def _wait(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_starts_stopped_and_serves_the_page(rig):
    folder, port, manager, live, played, hold = rig
    status, body = _req(port, "GET", "/")
    assert status == 200 and b"Iniciar" in body and b"Detener" in body
    status, body = _req(port, "GET", "/estado")
    state = json.loads(body)
    assert state["iniciado"] is False and state["pendientes"] == 3 and played == [] and live.commands == []


def test_iniciar_records_everything_pending(rig):
    folder, port, manager, live, played, hold = rig
    assert _req(port, "POST", "/iniciar")[0] == 200
    assert _wait(lambda: json.loads(_req(port, "GET", "/estado")[1])["grabados"] == 3)
    assert played == ["c1.wav", "c2.wav", "c3.wav"]
    assert json.loads(_req(port, "GET", "/estado")[1])["actividad"] == "esperando clips nuevos"


def test_detener_cuts_at_once_and_the_clip_is_recorded_again_next_time(rig):
    folder, port, manager, live, played, hold = rig
    hold["clip"] = "c2.wav"
    _req(port, "POST", "/iniciar")
    assert _wait(lambda: played[-1:] == ["c2.wav"])
    started = time.monotonic()
    state = json.loads(_req(port, "POST", "/detener")[1])
    assert time.monotonic() - started < 1.0 and state["iniciado"] is False
    assert live.commands[-1] == "parar"
    assert list(json.loads((folder / "colocados.json").read_text())) == ["1"]
    hold["clip"] = None
    _req(port, "POST", "/iniciar")
    assert _wait(lambda: json.loads(_req(port, "GET", "/estado")[1])["grabados"] == 3)
    assert played == ["c1.wav", "c2.wav", "c2.wav", "c3.wav"]


def test_other_websites_cannot_press_the_buttons(rig):
    folder, port, manager, live, played, hold = rig
    assert _req(port, "POST", "/iniciar", origin="https://evil.example")[0] == 403
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("POST", "/iniciar", headers={"Host": "evil.example:8765"})  # DNS rebinding
    assert conn.getresponse().status == 403
    conn.close()
    assert manager.running is False


def test_live_closed_is_shown_not_fatal(tmp_path):
    (tmp_path / "vesper_s01").mkdir()
    (tmp_path / "vesper_s01" / "manifest.json").write_text(json.dumps(
        {"clips": [{"clip": 1, "file": "c1.wav", "version": "v1"}]}))
    manager = panel.Manager(tmp_path, live_port=_free_port(), refresh=lambda f: None, interval=0.05)
    manager.start()
    assert _wait(lambda: manager.activity.startswith("Live no responde"))
    manager.halt()
    assert manager.state()["iniciado"] is False
