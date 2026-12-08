"""Play the approved Vesper clips into Ableton Live 12 through a virtual cable, as a real line input.

Runs on the user's Windows PC from actualizar.bat (a scheduled task, every minute):

    uv run --with sounddevice --with soundfile --with numpy linea.py [--dir CARPETA] [--prueba]

For each clip in <dir>/vesper_s01/manifest.json that is not yet in <dir>/colocados.json (or whose WAV changed), in
order: the VesperLinea Remote Script (127.0.0.1:9878) puts the playhead after the last recording on the line track
and switches Arrangement Record on, this script plays the WAV into "CABLE Input" (VB-Audio Virtual Cable), and
VesperLinea stops. Live records it from "CABLE Output" on the armed track. If Live is not open it exits quietly and
the next run tries again. A lock file keeps two runs from overlapping.

Nothing is played unless the user asked for it in the chat: <dir>/emision.json must say {"emitir": true}. The chat
switches it with `tools/entregar.py --emitir` / `--detener`; before every clip this script pulls the branch again
and stops at once if emission was switched off. `--prueba` (a 2 s tone) is a manual command and ignores the switch.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import socket
import sys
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


class LiveClosed(Exception):
    """VesperLinea is not answering: Live is closed or the control surface is not selected."""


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


def emission_on(folder: Path) -> bool:
    """True only when the chat switched emission on (a missing or broken file means off)."""
    try:
        return read_json(folder / "emision.json", {}).get("emitir") is True
    except ValueError:
        return False


def git_pull(folder: Path) -> None:
    if (folder / ".git").exists():
        import subprocess

        subprocess.run(["git", "pull", "--ff-only", "--quiet", "origin", "audio-entregas"], cwd=folder,
                       capture_output=True, timeout=60)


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
    """Return play(path_or_None, seconds_of_test_tone) that blocks until the audio has been sent to the cable."""
    import numpy as np
    import sounddevice as sd
    import soundfile as sf

    index, info = find_device(device_name)
    log.info("salida: %s", info["name"])

    def play(path: Path | None, tone_s: float = 2.0) -> float:
        if path is None:
            sr = 48000
            t = np.arange(int(sr * tone_s)) / sr
            audio = (0.25 * np.sin(2 * np.pi * 440 * t)).astype("float32")
        else:
            audio, sr = sf.read(str(path), dtype="float32", always_2d=False)
        if audio.ndim == 1 and info["max_output_channels"] >= 2:
            audio = np.stack([audio, audio], axis=1)
        sd.play(audio, sr, device=index, blocking=True)
        return len(audio) / sr

    return play


# ---------------------------------------------------------------------------------------------------- recording
def record(live: Linea, play, wav: Path | None, start_s: float) -> None:
    live.send("grabar_desde", segundos=round(start_s, 3))
    time.sleep(PREROLL_S)
    try:
        play(wav)
        time.sleep(TAIL_S)
    finally:
        live.send("parar")


def run(folder: Path, live: Linea, play, track: str = TRACK, test: bool = False, refresh=git_pull) -> int:
    """Record every pending clip while emission stays on; returns how many were recorded."""
    ready = live.send("preparar", nombre=track, entrada="Ext. In", canal="1")
    log.info("Live listo: pista %r, entrada %s %s, armada %s", ready.get("nombre"), ready.get("entrada"),
             ready.get("canal"), ready.get("armada"))
    end = float(ready.get("fin_s", 0.0))
    if test:
        start = end + ITEM_GAP_S if end else FIRST_S
        record(live, play, None, start)
        live.send("locator", segundos=start, nombre="prueba de línea")
        log.info("prueba: tono de 2 s grabado en %.1f s", start)
        return 1
    placed_path = folder / "colocados.json"
    placed = read_json(placed_path, {})
    manifest = read_json(folder / "vesper_s01" / "manifest.json", {"clips": []})
    todo = pending(manifest, placed)
    last_item = max(placed.values(), key=lambda p: p.get("inicio_s", 0), default={}).get("item")
    recorded = 0
    for clip in todo:
        refresh(folder)
        if not emission_on(folder):
            log.info("emisión detenida desde el chat: quedan %d clip(s) en espera", len(todo) - recorded)
            break
        new_item = clip.get("item") != last_item
        start = (end + (ITEM_GAP_S if new_item else GAP_S)) if end else FIRST_S
        record(live, play, folder / "vesper_s01" / clip["file"], start)
        if new_item and clip.get("item_label"):
            live.send("locator", segundos=start, nombre=clip["item_label"])
        end = float(live.send("estado", nombre=track).get("fin_s", start + clip.get("duration_s", 0)))
        placed[str(clip["clip"])] = {"version": clip["version"], "inicio_s": round(start, 3), "item": clip.get("item"),
                                     "file": clip["file"]}
        write_json(placed_path, placed)
        last_item = clip.get("item")
        recorded += 1
        log.info("clip %s grabado en %.1f s (%s)", clip["clip"], start, clip["file"])
    return recorded


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, default=Path(__file__).resolve().parent)
    ap.add_argument("--dispositivo", default="CABLE Input")
    ap.add_argument("--pista", default=TRACK)
    ap.add_argument("--puerto", type=int, default=9878)
    ap.add_argument("--prueba", action="store_true", help="record a 2 s tone to check the line")
    args = ap.parse_args(argv)
    for handler in list(log.handlers):
        log.removeHandler(handler)
        handler.close()
    log.setLevel(logging.INFO)
    log.propagate = False
    for handler in (logging.StreamHandler(sys.stdout), logging.FileHandler(args.dir / "vesper_sync.log", encoding="utf-8")):
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        log.addHandler(handler)
    with Lock(args.dir / "linea.lock") as lock:
        if lock is None:
            log.info("otra corrida sigue en curso")
            return 0
        manifest = read_json(args.dir / "vesper_s01" / "manifest.json", {"clips": []})
        if not args.prueba and (not emission_on(args.dir)
                                or not pending(manifest, read_json(args.dir / "colocados.json", {}))):
            return 0
        try:
            live = Linea(port=args.puerto)
        except LiveClosed:
            log.info("Live no responde en el puerto %d (cerrado o sin VesperLinea): se reintenta luego", args.puerto)
            return 0
        try:
            n = run(args.dir, live, make_player(args.dispositivo), args.pista, test=args.prueba)
        finally:
            live.close()
        if n:
            log.info("%d grabado(s) por la línea", n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
