"""Play the approved Vesper clips into Ableton Live 12 through a virtual cable, as a real line input.

The user's local panel (panel.py, http://127.0.0.1:8765) drives this: Iniciar runs `run()` in a loop, Detener cuts
the sound and the recording at once. The active story is named in <dir>/serie.json ({"activa": "umbral"}; default
vesper_s01). For each clip in <dir>/<serie>/manifest.json that is not yet in its colocados file (or whose WAV
changed), in order: the VesperLinea Remote Script (127.0.0.1:9878) puts the
playhead after the last recording on the line track and switches Arrangement Record on, this module plays the WAV
into "CABLE Input" (VB-Audio Virtual Cable), and VesperLinea stops. Live records it from "CABLE Output" on the armed
track. A clip cut by Detener is not marked, so the next Iniciar records it again in full.

From the command line (actualizar.bat, run every minute by the "Vesper sync" scheduled task) it records nothing: it
only makes sure the panel is running, stopped, and that the desktop has a "Vesper" shortcut to it.

    uv run --with sounddevice --with soundfile --with numpy linea.py [--dir CARPETA] [--prueba]

`--prueba` records a 2 s tone to check the line.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

log = logging.getLogger("linea")

TRACK = "Daniel · línea"
GAP_S = 1.5          # silence between clips of the same outline item
ITEM_GAP_S = 4.0     # silence before a new outline item (it also gets a locator)
FIRST_S = 1.0        # where the first clip starts on an empty track
PREROLL_S = 0.15     # after Live confirms it is recording, before the voice starts
TAIL_S = 0.5         # after the voice ends, before recording stops
LOCK_STALE_S = 30 * 60
PANEL_PORT = 8765


class LiveClosed(Exception):
    """VesperLinea is not answering: Live is closed or the control surface is not selected."""


class Stopped(Exception):
    """The user pressed Detener while a clip was playing."""


class Linea:
    """Newline-delimited JSON client for the VesperLinea Remote Script."""

    def __init__(self, host: str = "127.0.0.1", port: int = 9878, timeout: float = 30.0):
        try:
            self.sock = socket.create_connection((host, port), timeout=3.0)
        except OSError as error:
            raise LiveClosed(str(error)) from error
        self.sock.settimeout(timeout)
        self.buffer = b""

    def send(self, kind: str, **params) -> dict:
        self.sock.sendall((json.dumps({"type": kind, "params": params}) + "\n").encode("utf-8"))
        while b"\n" not in self.buffer:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise LiveClosed("VesperLinea closed the connection")
            self.buffer += chunk
        line, self.buffer = self.buffer.split(b"\n", 1)
        reply = json.loads(line.decode("utf-8"))
        if reply.get("status") != "success":
            raise RuntimeError(f"{kind}: {reply.get('message')}")
        return reply.get("result") or {}

    def close(self) -> None:
        self.sock.close()


# ---------------------------------------------------------------------------------------------------- state files
def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json(path: Path, data) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def git_pull(folder: Path) -> None:
    if (folder / ".git").exists():
        subprocess.run(["git", "pull", "--ff-only", "--quiet", "origin", "audio-entregas"], cwd=folder,
                       capture_output=True, timeout=60)


def active(folder: Path) -> tuple[str, Path, Path]:
    """(series, its manifest, its record of placed clips). Vesper keeps its original colocados.json."""
    name = read_json(folder / "serie.json", {}).get("activa") or "vesper_s01"
    placed = folder / ("colocados.json" if name == "vesper_s01" else f"colocados_{name}.json")
    return name, folder / name / "manifest.json", placed


def pending(manifest: dict, placed: dict) -> list[dict]:
    """Clips in manifest order whose current version has not been recorded yet."""
    return [c for c in manifest.get("clips", []) if placed.get(str(c["clip"]), {}).get("version") != c["version"]]


class Lock:
    def __init__(self, path: Path):
        self.path = path
        self.owned = False

    def __enter__(self):
        if self.path.exists() and time.time() - self.path.stat().st_mtime > LOCK_STALE_S:
            self.path.unlink()
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return None
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        self.owned = True
        return self

    def __exit__(self, *exc):
        if self.owned and self.path.exists():
            self.path.unlink()


# ---------------------------------------------------------------------------------------------------- playback
def find_device(name: str):
    import sounddevice as sd

    matches = [(i, d) for i, d in enumerate(sd.query_devices()) if d["max_output_channels"] > 0 and name.lower()
               in d["name"].lower()]
    if not matches:
        raise RuntimeError(f"no output device contains {name!r}: install VB-Cable (see instalar.ps1)")
    apis = sd.query_hostapis()
    matches.sort(key=lambda m: apis[m[1]["hostapi"]]["name"] != "MME")  # MME resamples for us
    return matches[0]


def make_player(device_name: str):
    """Return play(path_or_None, stop) that sends the audio to the cable; it returns when the audio ends and raises
    Stopped within about 20 ms of `stop` being set (the sound is cut at once). None plays a 2 s test tone."""
    import numpy as np
    import sounddevice as sd
    import soundfile as sf

    index, info = find_device(device_name)
    log.info("salida: %s", info["name"])

    def play(path: Path | None, stop: threading.Event | None = None) -> float:
        if path is None:
            sr = 48000
            t = np.arange(sr * 2) / sr
            audio = (0.25 * np.sin(2 * np.pi * 440 * t)).astype("float32")
        else:
            audio, sr = sf.read(str(path), dtype="float32", always_2d=False)
        if audio.ndim == 1 and info["max_output_channels"] >= 2:
            audio = np.stack([audio, audio], axis=1)
        duration = len(audio) / sr
        sd.play(audio, sr, device=index)
        deadline = time.monotonic() + duration + 2.0
        try:
            while time.monotonic() < deadline and sd.get_stream().active:
                if stop is not None and stop.is_set():
                    raise Stopped()
                time.sleep(0.02)
        finally:
            if stop is not None and stop.is_set():
                sd.stop()
        return duration

    return play


# ---------------------------------------------------------------------------------------------------- recording
def record(live: Linea, play, wav: Path | None, start_s: float, stop: threading.Event) -> None:
    """Record one clip from the line; raises Stopped (after stopping Live) if Detener was pressed."""
    live.send("grabar_desde", segundos=round(start_s, 3))
    try:
        if stop.wait(PREROLL_S):
            raise Stopped()
        play(wav, stop)
        stop.wait(TAIL_S)  # Detener during the tail still keeps the whole voice
    finally:
        live.send("parar")


def run(folder: Path, live: Linea, play, track: str | None = None, test: bool = False,
        stop: threading.Event | None = None, status=None) -> int:
    """Record every pending clip until done or stopped; returns how many were recorded completely."""
    stop = stop or threading.Event()
    status = status or (lambda text: None)
    series, manifest_path, placed_path = active(folder)
    manifest = read_json(manifest_path, {"clips": []})
    track = track or manifest.get("pista") or TRACK
    ready = live.send("preparar", nombre=track, entrada="Ext. In", canal="1")
    log.info("Live listo: pista %r, entrada %s %s, armada %s", ready.get("nombre"), ready.get("entrada"),
             ready.get("canal"), ready.get("armada"))
    end = float(ready.get("fin_s", 0.0))
    if test:
        start = end + ITEM_GAP_S if end else FIRST_S
        record(live, play, None, start, stop)
        live.send("locator", segundos=start, nombre="prueba de línea")
        log.info("prueba: tono de 2 s grabado en %.1f s", start)
        return 1
    placed = read_json(placed_path, {})
    last_item = max(placed.values(), key=lambda p: p.get("inicio_s", 0), default={}).get("item")
    recorded = 0
    for clip in pending(manifest, placed):
        if stop.is_set():
            break
        new_item = clip.get("item") != last_item
        start = (end + (ITEM_GAP_S if new_item else GAP_S)) if end else FIRST_S
        status(f"grabando clip {clip['clip']}")
        try:
            record(live, play, manifest_path.parent / clip["file"], start, stop)
        except Stopped:
            log.info("detenido: clip %s cortado; se grabará completo en el próximo Iniciar", clip["clip"])
            break
        # Mark it first: nothing after the recording (locator, position) may make the same clip play again.
        placed[str(clip["clip"])] = {"version": clip["version"], "inicio_s": round(start, 3), "item": clip.get("item"),
                                     "file": clip["file"]}
        write_json(placed_path, placed)
        if new_item and clip.get("item_label"):
            try:
                live.send("locator", segundos=start, nombre=clip["item_label"])
            except Exception as error:  # a missing locator name is cosmetic
                log.info("locator de %s sin nombre: %s", clip["clip"], error)
        # Never trust a stale end from Live: the next clip always starts after this one.
        try:
            reported = float(live.send("estado", nombre=track).get("fin_s", 0.0))
        except RuntimeError:
            reported = 0.0
        end = max(reported, start + float(clip.get("duration_s", 0)))
        last_item = clip.get("item")
        recorded += 1
        log.info("clip %s grabado en %.1f s (%s)", clip["clip"], start, clip["file"])
    return recorded


# ---------------------------------------------------------------------------------------------------- the panel
def panel_running(port: int = PANEL_PORT) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1.0).close()
        return True
    except OSError:
        return False


def desktop_shortcut(port: int = PANEL_PORT) -> Path | None:
    """Create Desktop\\Vesper.url (opens the panel) once; returns its path."""
    home = Path(os.environ.get("USERPROFILE", Path.home()))
    for desktop in (home / "Desktop", home / "OneDrive" / "Desktop", home / "OneDrive" / "Escritorio",
                    home / "Escritorio"):
        if desktop.is_dir():
            link = desktop / "Vesper.url"
            if not link.exists():
                link.write_text(f"[InternetShortcut]\r\nURL=http://127.0.0.1:{port}/\r\n", encoding="ascii")
            return link
    return None


def start_panel(folder: Path, port: int = PANEL_PORT, spawn=subprocess.Popen) -> bool:
    """Start panel.py in the background (no window) unless it is already answering; True if started."""
    if panel_running(port):
        return False
    panel = [str(Path(__file__).with_name("panel.py")), "--dir", str(folder), "--puerto", str(port)]
    uv = shutil.which("uv")
    # Through uv, like actualizar.bat: sys.executable inside `uv run --with` lacks the overlay (no sounddevice).
    cmd = ([uv, "run", "--quiet", "--with", "sounddevice", "--with", "soundfile", "--with", "numpy", "python", *panel]
           if uv else [sys.executable, *panel])
    kwargs = {"cwd": str(folder), "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
              "stderr": subprocess.DEVNULL}
    if os.name == "nt":  # detached, no console, and outside the scheduled task's job so it outlives actualizar.bat
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        try:
            spawn(cmd, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **kwargs)
        except OSError:
            spawn(cmd, creationflags=flags, **kwargs)
    else:
        spawn(cmd, start_new_session=True, **kwargs)
    return True


def setup_logging(folder: Path) -> None:
    for handler in list(log.handlers):
        log.removeHandler(handler)
        handler.close()
    log.setLevel(logging.INFO)
    log.propagate = False
    for handler in (logging.StreamHandler(sys.stdout), logging.FileHandler(folder / "vesper_sync.log", encoding="utf-8")):
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        log.addHandler(handler)


def main(argv: list[str] | None = None, spawn=subprocess.Popen) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, default=Path(__file__).resolve().parent)
    ap.add_argument("--dispositivo", default="CABLE Input")
    ap.add_argument("--pista", default=None, help="track name (default: the active story's, or " + TRACK + ")")
    ap.add_argument("--puerto", type=int, default=9878, help="VesperLinea's port in Live")
    ap.add_argument("--panel", type=int, default=PANEL_PORT, help="the local panel's port")
    ap.add_argument("--prueba", action="store_true", help="record a 2 s tone to check the line")
    args = ap.parse_args(argv)
    setup_logging(args.dir)
    if not args.prueba:
        if start_panel(args.dir, args.panel, spawn):
            log.info("panel iniciado (detenido) en http://127.0.0.1:%d", args.panel)
        desktop_shortcut(args.panel)
        return 0
    with Lock(args.dir / "linea.lock") as lock:
        if lock is None:
            log.info("el panel está grabando: pulsa Detener antes de la prueba")
            return 0
        try:
            live = Linea(port=args.puerto)
        except LiveClosed:
            log.info("Live no responde en el puerto %d (cerrado o sin VesperLinea)", args.puerto)
            return 0
        try:
            run(args.dir, live, make_player(args.dispositivo), args.pista, test=True)
        finally:
            live.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
