@echo off
rem Vesper sync: trae las entregas nuevas y las graba en Ableton por la linea (VB-Cable).
rem Lo corre la tarea programada "Vesper sync" cada minuto; tambien se puede abrir a mano.
setlocal
cd /d "%~dp0"
git pull --ff-only --quiet origin audio-entregas >> vesper_sync.log 2>&1
rem Mantener al dia el Remote Script (Live lo lee al abrir o al reelegirlo en Control Surface).
if not defined VESPER_REMOTE_SCRIPTS set "VESPER_REMOTE_SCRIPTS=%USERPROFILE%\Documents\Ableton\User Library\Remote Scripts"
if exist "%VESPER_REMOTE_SCRIPTS%" robocopy "%~dp0VesperLinea" "%VESPER_REMOTE_SCRIPTS%\VesperLinea" /MIR /NJH /NJS /NFL /NDL /NP >nul
uv run --quiet --with sounddevice --with soundfile --with numpy python "%~dp0linea.py" %*
endlocal
