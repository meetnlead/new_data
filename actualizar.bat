@echo off
rem Vesper sync: trae las entregas nuevas y mantiene abierto el panel (http://127.0.0.1:8765).
rem No toca Ableton: el audio solo sale por la linea (VB-Cable) cuando pulsas Iniciar en el panel.
setlocal
cd /d "%~dp0"
git pull --ff-only --quiet origin audio-entregas >> vesper_sync.log 2>&1
uv run --quiet --with sounddevice --with soundfile --with numpy python "%~dp0linea.py" %*
endlocal
