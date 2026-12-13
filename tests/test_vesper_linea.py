"""The VesperLinea Remote Script against a simulated Live: commands run step by step on 'Live's main thread'."""

import importlib.util
import json
import socket
import sys
import threading
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


class Opt:
    def __init__(self, name):
        self.display_name = name


class Clip:
    def __init__(self, start, end):
        self.start_time, self.end_time = start, end


class Track:
    def __init__(self, name):
        self.name, self.arm, self.can_be_armed, self.current_monitoring_state = name, False, True, 1
        self.available_input_routing_types = [Opt("Ext. In"), Opt("Resampling")]
        self.input_routing_type = self.available_input_routing_types[0]
        self.available_input_routing_channels = [Opt("1/2"), Opt("1"), Opt("2")]
        self.input_routing_channel = self.available_input_routing_channels[0]
        self.arrangement_clips = []


class Cue:
    def __init__(self, time):
        self.time, self.name = time, ""


class Song:
    """Playhead moves and transport changes land one tick later, as in Live."""

    def __init__(self):
        self.tempo, self.is_playing, self.record_mode, self.loop = 120.0, False, False, True
        self.current_song_time, self.tracks, self.cue_points = 0.0, [Track("Audio")], []
        self._pending = []
        self._rec_start = None

    def create_audio_track(self, index):
        self.tracks.append(Track("Audio"))

    def start_playing(self):
        raise AssertionError("start_playing plays from the start marker: use continue_playing")

    def continue_playing(self):
        self._pending.append(lambda: setattr(self, "is_playing", True))
        self._rec_start = self.current_song_time

    def stop_playing(self):
        def stop():
            if self.is_playing and self.record_mode:
                for t in self.tracks:
                    if t.arm:
                        t.arrangement_clips.append(Clip(self._rec_start, self._rec_start + 4.0))
            self.is_playing = False
        self._pending.append(stop)

    def set_or_delete_cue(self):
        self._pending.append(lambda: self.cue_points.append(Cue(self.current_song_time)))

    def tick(self):
        pending, self._pending = self._pending, []
        for f in pending:
            f()


@pytest.fixture
def script(monkeypatch):
    class ControlSurface:
        def __init__(self, c_instance):
            self._c = c_instance

        def song(self):
            return self._c

        def update_display(self):
            pass

        def disconnect(self):
            pass

        def log_message(self, *a):
            pass

        def show_message(self, *a):
            pass

    framework = types.ModuleType("_Framework")
    cs = types.ModuleType("_Framework.ControlSurface")
    cs.ControlSurface = ControlSurface
    monkeypatch.setitem(sys.modules, "_Framework", framework)
    monkeypatch.setitem(sys.modules, "_Framework.ControlSurface", cs)
    spec = importlib.util.spec_from_file_location("vesperlinea", ROOT / "tools/ableton/VesperLinea/__init__.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        monkeypatch.setattr(mod, "PORT", s.getsockname()[1])
    song = Song()
    surface = mod.create_instance(song)
    stop = threading.Event()

    def live_main_thread():
        while not stop.is_set():
            song.tick()
            surface.update_display()
            time.sleep(0.005)

    threading.Thread(target=live_main_thread, daemon=True).start()
    time.sleep(0.1)
    yield mod, song
    stop.set()
    surface.disconnect()


def _client(mod):
    sock = socket.create_connection(("127.0.0.1", mod.PORT), timeout=5)
    f = sock.makefile("rwb")

    def send(kind, **params):
        f.write((json.dumps({"type": kind, "params": params}) + "\n").encode())
        f.flush()
        return json.loads(f.readline())

    return sock, send


def test_prepare_record_stop_and_locator(script):
    mod, song = script
    sock, send = _client(mod)
    song.tracks[0].arm = True  # an old line track left armed
    r = send("preparar", nombre="Daniel · línea", entrada="Ext. In", canal="1")
    assert r["status"] == "success", r
    assert song.tracks[0].arm is False  # only the line track records
    track = song.tracks[-1]
    assert track.name == "Daniel · línea" and track.arm and track.current_monitoring_state == mod.MONITOR_OFF
    assert track.input_routing_channel.display_name == "1" and song.tempo == 60.0
    assert send("preparar", nombre="Daniel · línea")["result"]["pista"] == 1  # found, not created twice
    assert len(song.tracks) == 2
    r = send("grabar_desde", segundos=1.0)
    assert r["status"] == "success" and song.is_playing and song.record_mode and song.current_song_time == 1.0
    assert song.loop is False
    assert send("parar")["status"] == "success" and not song.is_playing and not song.record_mode
    assert send("estado", nombre="Daniel · línea")["result"]["fin_s"] == 5.0
    r = send("locator", segundos=1.0, nombre="15 · 069:40 reflexión")
    assert r["result"] == {"creado": True, "nombre": "15 · 069:40 reflexión"}
    assert send("locator", segundos=1.0, nombre="otro")["result"]["creado"] is False
    assert send("nada")["status"] == "error"
    sock.close()


def test_unknown_input_is_reported(script):
    mod, song = script
    sock, send = _client(mod)
    r = send("preparar", nombre="X", entrada="CABLE")
    assert r["status"] == "error" and "Ext. In" in r["message"]
    sock.close()
