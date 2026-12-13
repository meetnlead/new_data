# VesperLinea: a minimal Ableton Live 12 Remote Script that records an armed audio track from its line input.
#
# AbletonMCP (ahujasid/ableton-mcp) can prepare a set but cannot press Arrangement Record, so this script does only
# that: it listens on 127.0.0.1:9878 for newline-delimited JSON {"type": ..., "params": {...}} and answers
# {"status": "success", "result": ...} or {"status": "error", "message": ...}. Socket threads only enqueue; every
# Live API call runs on Live's main thread from update_display(), one small step per tick.
#
# Commands:
#   estado                               transport, tempo, the line track and where its last recording ends
#   preparar {nombre, entrada, canal}    find or create the audio track, input from Ext. In, armed, monitor Off, 60 BPM
#   grabar_desde {segundos}              move the playhead there, switch Arrangement Record on and start playing
#   parar                                stop playing and switch Arrangement Record off
#   locator {segundos, nombre}           create (or rename) a locator at that time
from __future__ import absolute_import, print_function, unicode_literals

import json
import socket
import threading
import time

try:
    import queue
except ImportError:  # pragma: no cover - Live 12 runs Python 3
    import Queue as queue

from _Framework.ControlSurface import ControlSurface

HOST = "127.0.0.1"
PORT = 9878
VERSION = "1.2.0"
MAX_TICKS = 100  # about 10 s at Live's ~100 ms display tick
MONITOR_OFF = 2  # Track.current_monitoring_state: 0 In, 1 Auto, 2 Off


def create_instance(c_instance):
    return VesperLinea(c_instance)


class _Request(object):
    def __init__(self, command):
        self.command = command
        self.done = threading.Event()
        self.response = None


class VesperLinea(ControlSurface):
    def __init__(self, c_instance):
        ControlSurface.__init__(self, c_instance)
        self._song = self.song()
        self._requests = queue.Queue(maxsize=32)
        self._current = None  # (request, generator, ticks)
        self._running = True
        self._server = None
        self._thread = threading.Thread(target=self._serve)
        self._thread.daemon = True
        self._thread.start()
        self.log_message("VesperLinea %s listening on %s:%d" % (VERSION, HOST, PORT))
        self.show_message("VesperLinea listo")

    # ------------------------------------------------------------------ sockets (worker threads)
    def _serve(self):
        try:
            self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._server.bind((HOST, PORT))
            self._server.listen(2)
            self._server.settimeout(1.0)
        except Exception as error:
            self.log_message("VesperLinea could not listen: %s" % error)
            return
        while self._running:
            try:
                client, _ = self._server.accept()
            except socket.timeout:
                continue
            except Exception:
                break
            worker = threading.Thread(target=self._handle, args=(client,))
            worker.daemon = True
            worker.start()

    def _handle(self, client):
        buffer = b""
        try:
            while self._running:
                data = client.recv(65536)
                if not data:
                    break
                buffer += data
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        command = json.loads(line.decode("utf-8"))
                    except ValueError as error:
                        response = {"status": "error", "message": "invalid JSON: %s" % error}
                    else:
                        response = self._submit(command)
                    client.sendall((json.dumps(response) + "\n").encode("utf-8"))
        except Exception as error:
            self.log_message("VesperLinea client error: %s" % error)
        finally:
            try:
                client.close()
            except Exception:
                pass

    def _submit(self, command):
        request = _Request(command)
        try:
            self._requests.put_nowait(request)
        except queue.Full:
            return {"status": "error", "message": "busy"}
        if not request.done.wait(MAX_TICKS * 0.1 + 20):
            return {"status": "error", "message": "timeout waiting for Live's main thread"}
        return request.response

    # ------------------------------------------------------------------ main thread
    def update_display(self):
        ControlSurface.update_display(self)
        try:
            self._tick()
        except Exception as error:  # never let an error break Live's display loop
            self.log_message("VesperLinea tick error: %s" % error)

    def _tick(self):
        if self._current is None:
            try:
                request = self._requests.get_nowait()
            except queue.Empty:
                return
            handler = getattr(self, "_cmd_" + str(request.command.get("type")), None)
            if handler is None:
                self._finish(request, {"status": "error", "message": "unknown command"})
                return
            try:
                steps = handler(request.command.get("params") or {})
            except Exception as error:
                self._finish(request, {"status": "error", "message": str(error)})
                return
            self._current = [request, steps, 0]
        request, steps, ticks = self._current
        try:
            result = next(steps)
        except StopIteration as stop:
            self._finish(request, {"status": "success", "result": getattr(stop, "value", None)})
            return
        except Exception as error:
            self._finish(request, {"status": "error", "message": str(error)})
            return
        if result is not None:  # a step may also return early by yielding a dict
            self._finish(request, {"status": "success", "result": result})
            return
        self._current[2] = ticks + 1
        if self._current[2] > MAX_TICKS:
            self._finish(request, {"status": "error", "message": "Live did not reach the requested state"})

    def _finish(self, request, response):
        self._current = None
        request.response = response
        request.done.set()

    def disconnect(self):
        self._running = False
        try:
            if self._server:
                self._server.close()
        except Exception:
            pass
        ControlSurface.disconnect(self)

    # ------------------------------------------------------------------ helpers
    def _beats(self, seconds):
        return float(seconds) * float(self._song.tempo) / 60.0

    def _seconds(self, beats):
        return float(beats) * 60.0 / float(self._song.tempo)

    def _find_track(self, name):
        for index, track in enumerate(self._song.tracks):
            if track.name == name:
                return index, track
        return None, None

    def _line_end_seconds(self, track):
        end = 0.0
        for clip in getattr(track, "arrangement_clips", []):
            end = max(end, float(clip.end_time))
        return self._seconds(end)

    def _choose(self, options, wanted):
        for option in options:
            if option.display_name == wanted:
                return option
        for option in options:
            if wanted.lower() in option.display_name.lower():
                return option
        return None

    # ------------------------------------------------------------------ commands (generators: yield = wait a tick)
    def _cmd_estado(self, params):
        song = self._song
        index, track = self._find_track(params.get("nombre", ""))
        result = {"version": VERSION, "is_playing": bool(song.is_playing), "record_mode": bool(song.record_mode),
                  "tempo": float(song.tempo), "segundos": self._seconds(song.current_song_time), "pista": index}
        if track is not None:
            result.update({"armada": bool(track.arm), "entrada": track.input_routing_type.display_name,
                           "canal": track.input_routing_channel.display_name,
                           "fin_s": self._line_end_seconds(track)})
        return result
        yield  # noqa: unreachable - makes this a generator

    def _cmd_preparar(self, params):
        song = self._song
        name = params.get("nombre") or "Daniel linea"
        if song.is_playing:
            song.stop_playing()
            yield
        if abs(float(song.tempo) - 60.0) > 1e-6:
            song.tempo = 60.0
        index, track = self._find_track(name)
        if track is None:
            song.create_audio_track(-1)
            yield
            index = len(song.tracks) - 1
            track = song.tracks[index]
            track.name = name
        kind = self._choose(list(track.available_input_routing_types), params.get("entrada") or "Ext. In")
        if kind is None:
            raise ValueError("no input called %r; available: %s" % (
                params.get("entrada"), [o.display_name for o in track.available_input_routing_types]))
        track.input_routing_type = kind
        yield
        channel = self._choose(list(track.available_input_routing_channels), params.get("canal") or "1")
        if channel is not None:
            track.input_routing_channel = channel
        track.current_monitoring_state = MONITOR_OFF
        for other in song.tracks:  # Live records every armed track: only the line track may be armed
            if other is not track and getattr(other, "can_be_armed", False) and other.arm:
                other.arm = False
        if track.can_be_armed:
            track.arm = True
        yield
        return {"pista": index, "nombre": track.name, "entrada": track.input_routing_type.display_name,
                "canal": track.input_routing_channel.display_name, "armada": bool(track.arm),
                "tempo": float(song.tempo), "fin_s": self._line_end_seconds(track),
                "canales_disponibles": [o.display_name for o in track.available_input_routing_channels]}

    def _cmd_grabar_desde(self, params):
        song = self._song
        target = self._beats(float(params["segundos"]))
        if song.is_playing:
            song.stop_playing()
            yield
        song.record_mode = False
        if getattr(song, "loop", False):
            song.loop = False  # an Arrangement loop would send the playhead back over what was just recorded
        song.current_song_time = target
        while abs(float(song.current_song_time) - target) > 1e-3:
            yield
        song.record_mode = True
        # continue_playing starts where the playhead is; start_playing would start from Live's start marker
        song.continue_playing()
        while not song.is_playing:
            yield
        if abs(float(song.current_song_time) - target) > 0.5:  # Live started elsewhere: jump to the target
            song.current_song_time = target
            yield
        return {"grabando": bool(song.record_mode), "segundos": self._seconds(song.current_song_time)}

    def _cmd_parar(self, params):
        song = self._song
        song.stop_playing()
        while song.is_playing:  # let Live close the take before Arrangement Record goes off
            yield
        song.record_mode = False
        return {"segundos": self._seconds(song.current_song_time)}

    def _cmd_locator(self, params):
        song = self._song
        target = self._beats(float(params["segundos"]))
        name = str(params.get("nombre", ""))[:256]
        if song.is_playing:
            song.stop_playing()
            yield
        for cue in song.cue_points:
            if abs(cue.time - target) < 0.01:
                cue.name = name
                return {"creado": False, "nombre": cue.name}
        before = set(round(float(cue.time), 3) for cue in song.cue_points)
        song.current_song_time = target
        while abs(float(song.current_song_time) - target) > 1e-3:
            yield
        song.set_or_delete_cue()
        for _ in range(20):
            yield
            # Live may snap the new locator to the grid: take the one that was not there before.
            for cue in song.cue_points:
                if round(float(cue.time), 3) not in before:
                    cue.name = name
                    return {"creado": True, "nombre": cue.name}
        raise ValueError("the locator did not appear")
