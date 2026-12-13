"""Send the delivered transmissions into Ableton Live 12 through a virtual cable, as a live line input.

Ableton records all the time: the user arms the line track (input from "CABLE Output") and presses Record once. This
module never touches Live. The local panel (panel.py, http://127.0.0.1:8765) drives it: Iniciar plays every pending
transmission of the active story into "CABLE Input" (VB-Audio Virtual Cable), one after another with a few seconds of
silence, as each arrives; Detener cuts the sound at once. A transmission cut halfway is not marked and plays again,
whole, on the next Iniciar.

The active story is named in <dir>/serie.json ({"activa": "umbral"}; default vesper_s01); its transmissions are in
<dir>/<serie>/manifest.json and what already sounded in its colocados file.

From the command line (actualizar.bat, run every minute by the "Vesper sync" scheduled task) it sends nothing: it
only makes sure the panel is running, stopped, and that the desktop has a "Vesper" shortcut to it.

    uv run --with sounddevice --with soundfile --with numpy linea.py [--dir CARPETA] [--prueba]

`--prueba` sends a 2 s tone into the cable to check the line.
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

GAP_S = 3.0          # silence between two transmissions on the line
LOCK_STALE_S = 30 * 60
PANEL_PORT = 8765


class Stopped(Exception):
    """The user pressed Detener while a clip was playing."""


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
def stream(folder: Path, play, stop: threading.Event | None = None, status=None, gap_s: float = GAP_S) -> int:
    """Play every pending transmission into the cable, in order, until done or stopped; returns how many sounded."""
    stop = stop or threading.Event()
    status = status or (lambda text: None)
    series, manifest_path, placed_path = active(folder)
    manifest = read_json(manifest_path, {"clips": []})
    placed = read_json(placed_path, {})
    sounded = 0
    for clip in pending(manifest, placed):
        if stop.is_set():
            break
        status(f"sonando: {clip.get('item_label') or clip['clip']}")
        try:
            play(manifest_path.parent / clip["file"], stop)
        except Stopped:
            log.info("detenido: %s cortado; sonará completo en el próximo Iniciar", clip["clip"])
            break
        placed[str(clip["clip"])] = {"version": clip["version"], "file": clip["file"],
                                     "emitido": time.strftime("%Y-%m-%d %H:%M:%S")}
        write_json(placed_path, placed)
        sounded += 1
        log.info("%s %s enviado por la línea (%s)", series, clip["clip"], clip["file"])
        if stop.wait(gap_s):
            break
    return sounded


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
    ap.add_argument("--panel", type=int, default=PANEL_PORT, help="the local panel's port")
    ap.add_argument("--prueba", action="store_true", help="send a 2 s tone into the cable to check the line")
    args = ap.parse_args(argv)
    setup_logging(args.dir)
    if not args.prueba:
        if start_panel(args.dir, args.panel, spawn):
            log.info("panel iniciado (detenido) en http://127.0.0.1:%d", args.panel)
        desktop_shortcut(args.panel)
        return 0
    with Lock(args.dir / "linea.lock") as lock:
        if lock is None:
            log.info("el panel está enviando audio: pulsa Detener antes de la prueba")
            return 0
        make_player(args.dispositivo)(None)
        log.info("prueba: tono de 2 s enviado por la línea")
    return 0


if __name__ == "__main__":
    sys.exit(main())
