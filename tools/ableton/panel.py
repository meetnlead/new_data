"""Vesper's local panel: http://127.0.0.1:8765 with two buttons, Iniciar and Detener.

Iniciar starts the manager: every 30 s it pulls the audio-entregas branch and, if Live answers on VesperLinea's port,
plays every pending clip into the virtual cable while Live records it (linea.run). Detener cuts the sound and the
recording at once; a clip cut halfway is not marked and is recorded again in full on the next Iniciar. The panel
always starts stopped. It only listens on 127.0.0.1 and only accepts button presses from its own page.

    uv run --with sounddevice --with soundfile --with numpy panel.py [--dir CARPETA] [--puerto 8765]
"""
from __future__ import annotations

import argparse
import collections
import json
import logging
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import linea  # noqa: E402

log = linea.log
INTERVAL_S = 5.0  # new transmissions go into Live within seconds of being delivered


class Manager:
    """Runs linea.run in a background thread between Iniciar and Detener."""

    def __init__(self, folder: Path, live_port: int = 9878, device: str = "CABLE Input", track: str | None = None,
                 connect=None, player_factory=None, refresh=None, interval: float = INTERVAL_S):
        self.folder, self.live_port, self.device, self.track = folder, live_port, device, track
        self.connect = connect or (lambda: linea.Linea(port=self.live_port))
        self.player_factory = player_factory or linea.make_player
        self.refresh = refresh or linea.git_pull
        self.interval = interval
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None
        self.player = None
        self.activity = "detenido"
        self.lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def start(self) -> None:
        with self.lock:
            if self.running:
                return
            self.stop.clear()
            self.activity = "iniciando"
            self.thread = threading.Thread(target=self._loop, name="gestor", daemon=True)
            self.thread.start()
            log.info("Iniciar pulsado")

    def halt(self, wait: float = 5.0) -> None:
        with self.lock:
            if not self.running:
                self.activity = "detenido"
                return
            self.stop.set()
            log.info("Detener pulsado")
            thread = self.thread
        thread.join(wait)
        self.activity = "detenido"

    def _set(self, text: str) -> None:
        self.activity = text

    def _loop(self) -> None:
        while not self.stop.is_set():
            try:
                self._set("sincronizando")
                self.refresh(self.folder)
                _, manifest_path, placed_path = linea.active(self.folder)
                todo = linea.pending(linea.read_json(manifest_path, {"clips": []}), linea.read_json(placed_path, {}))
                if todo:
                    self._pass()
                else:
                    self._set("esperando clips nuevos")
            except Exception as error:  # keep the manager alive; show the problem in the panel
                log.info("error: %s", error)
                self._set(f"error: {error}")
            self.stop.wait(self.interval)
        self._set("detenido")

    def _pass(self) -> None:
        try:
            live = self.connect()
        except linea.LiveClosed:
            self._set("Live no responde: ábrelo y elige VesperLinea en Control Surface")
            return
        try:
            if self.player is None:
                self.player = self.player_factory(self.device)
            with linea.Lock(self.folder / "linea.lock") as lock:
                if lock is None:
                    self._set("otra grabación (prueba de línea) sigue en curso")
                    return
                linea.run(self.folder, live, self.player, self.track, stop=self.stop, status=self._set)
        finally:
            live.close()
        if not self.stop.is_set():
            self._set("esperando clips nuevos")

    def state(self) -> dict:
        series, manifest_path, placed_path = linea.active(self.folder)
        manifest = linea.read_json(manifest_path, {"clips": []})
        placed = linea.read_json(placed_path, {})
        return {"iniciado": self.running and not self.stop.is_set(), "actividad": self.activity,
                "pendientes": len(linea.pending(manifest, placed)), "grabados": len(placed),
                "total": len(manifest.get("clips", [])), "serie": series, "registro": list(LOG_TAIL)}


LOG_TAIL: collections.deque[str] = collections.deque(maxlen=12)


class _Tail(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        LOG_TAIL.append(self.format(record))


PAGE = """<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><title>Vesper</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 body{font-family:system-ui,Segoe UI,sans-serif;background:#111418;color:#e8e8e8;margin:0;display:flex;
      justify-content:center}
 main{max-width:560px;width:100%;padding:40px 24px}
 h1{font-size:20px;font-weight:600;margin:0 0 4px} .sub{color:#8a929c;font-size:13px;margin-bottom:28px}
 .botones{display:flex;gap:14px} button{flex:1;font-size:20px;padding:22px;border:0;border-radius:10px;
      cursor:pointer;color:#fff;font-weight:600} button:disabled{opacity:.35;cursor:default}
 #iniciar{background:#1f8a4c} #detener{background:#c0392b}
 .estado{margin-top:26px;padding:16px;border-radius:10px;background:#1b2026;font-size:15px;line-height:1.6}
 .punto{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:8px;background:#555}
 .on .punto{background:#2ecc71;box-shadow:0 0 8px #2ecc71}
 pre{font-size:12px;color:#9aa3ad;white-space:pre-wrap;margin:16px 0 0;max-height:220px;overflow:auto}
</style></head><body><main>
<h1>Vesper · entrada de línea</h1><div class="sub">Ableton Live 12 · VB-Cable · VesperLinea</div>
<div class="botones"><button id="iniciar">Iniciar</button><button id="detener">Detener</button></div>
<div class="estado" id="estado"><span class="punto"></span><b id="modo">…</b><div id="actividad"></div>
<div id="cuenta"></div></div><pre id="registro"></pre>
<script>
async function enviar(ruta){await fetch(ruta,{method:"POST"});refrescar();}
document.getElementById("iniciar").onclick=()=>enviar("/iniciar");
document.getElementById("detener").onclick=()=>enviar("/detener");
async function refrescar(){
 try{const r=await fetch("/estado");const s=await r.json();
  document.getElementById("estado").className="estado"+(s.iniciado?" on":"");
  document.getElementById("modo").textContent=s.iniciado?"Iniciado":"Detenido";
  document.getElementById("actividad").textContent=s.actividad;
  document.getElementById("cuenta").textContent=s.serie+" · "+s.grabados+" grabados · "+s.pendientes+" pendientes · "+s.total+" entregados";
  document.getElementById("registro").textContent=s.registro.join("\\n");
  document.getElementById("iniciar").disabled=s.iniciado;document.getElementById("detener").disabled=!s.iniciado;
 }catch(e){document.getElementById("modo").textContent="Panel apagado";}
}
refrescar();setInterval(refrescar,1000);
</script></main></body></html>"""


def make_handler(manager: Manager, port: int):
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    allowed_origins = {f"http://{h}" for h in allowed_hosts}

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, kind: str = "application/json; charset=utf-8") -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _trusted(self) -> bool:
            # Only this page may press the buttons: blocks other websites (CSRF) and DNS rebinding.
            if self.headers.get("Host") not in allowed_hosts:
                return False
            origin = self.headers.get("Origin")
            return origin is None or origin in allowed_origins

        def do_GET(self):
            if self.headers.get("Host") not in allowed_hosts:
                return self._send(403, b'{"error": "host"}')
            if self.path == "/":
                return self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            if self.path == "/estado":
                return self._send(200, json.dumps(manager.state(), ensure_ascii=False).encode("utf-8"))
            self._send(404, b'{"error": "not found"}')

        def do_POST(self):
            if not self._trusted():
                return self._send(403, b'{"error": "origin"}')
            if self.path == "/iniciar":
                manager.start()
            elif self.path == "/detener":
                manager.halt()
            else:
                return self._send(404, b'{"error": "not found"}')
            self._send(200, json.dumps(manager.state(), ensure_ascii=False).encode("utf-8"))

        def log_message(self, *args):  # keep the console and the log file quiet
            pass

    return Handler


class _Server(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets a second panel bind the same port while the old one keeps answering the browser:
    # refuse instead, so an old panel can never hide a new one.
    allow_reuse_address = os.name != "nt"


def serve(manager: Manager, port: int) -> ThreadingHTTPServer:
    return _Server(("127.0.0.1", port), make_handler(manager, port))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, default=Path(__file__).resolve().parent)
    ap.add_argument("--puerto", type=int, default=linea.PANEL_PORT)
    ap.add_argument("--live", type=int, default=9878, help="VesperLinea's port in Live")
    ap.add_argument("--dispositivo", default="CABLE Input")
    args = ap.parse_args(argv)
    linea.setup_logging(args.dir)
    tail = _Tail()
    tail.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
    log.addHandler(tail)
    manager = Manager(args.dir, args.live, args.dispositivo)
    server = serve(manager, args.puerto)
    log.info("panel en http://127.0.0.1:%d (detenido)", args.puerto)
    try:
        server.serve_forever()
    finally:
        manager.halt()
    return 0


if __name__ == "__main__":
    sys.exit(main())
