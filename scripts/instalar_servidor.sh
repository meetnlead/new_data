#!/usr/bin/env bash
# Install the production server (Bark on CPU with int8 + Whisper QA) on any Linux: a cloud VM, Kaggle, Colab or Docker.
# Safe to run again: every step skips what is already done.
#
#   bash scripts/instalar_servidor.sh                 # venv in .venv, CPU, models downloaded
#   bash scripts/instalar_servidor.sh --sin-venv      # Kaggle / Colab: use the notebook's Python
#   bash scripts/instalar_servidor.sh --lock          # the exact versions that recorded clips 001-032
#   bash scripts/instalar_servidor.sh --gpu           # CUDA torch (int8 is CPU only: use the worker with --no-int8)
#   bash scripts/instalar_servidor.sh --sin-modelos   # skip the ~8 GB model download (Docker builds)
#
# Models go to the usual caches (~/.cache/suno, ~/.cache/huggingface); set XDG_CACHE_HOME and HF_HOME to move them,
# e.g. to a volume or /kaggle/working.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="$ROOT/.venv"
USE_VENV=1
LOCK=0
GPU=0
MODELS=1
while [[ $# -gt 0 ]]; do
  case "$1" in
    --venv) VENV="$2"; shift ;;
    --sin-venv) USE_VENV=0 ;;
    --lock) LOCK=1 ;;
    --gpu) GPU=1 ;;
    --sin-modelos) MODELS=0 ;;
    -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
    *) echo "opción desconocida: $1" >&2; exit 2 ;;
  esac
  shift
done

paso() { printf '\n== %s\n' "$*"; }

paso "1. Paquetes del sistema (python3, git, ffmpeg, libsndfile)"
missing=()
command -v git >/dev/null || missing+=(git)
command -v ffmpeg >/dev/null || missing+=(ffmpeg)
ldconfig -p 2>/dev/null | grep -q libsndfile || missing+=(libsndfile1)
command -v python3 >/dev/null || missing+=(python3 python3-venv python3-pip)
if [[ ${#missing[@]} -gt 0 ]]; then
  if [[ $(id -u) -eq 0 ]] && command -v apt-get >/dev/null; then
    apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${missing[@]}"
  else
    echo "faltan: ${missing[*]} — instálalos (con apt, dnf o el gestor del servidor) y vuelve a correr esto" >&2
    exit 1
  fi
fi
python3 -c 'import sys; assert sys.version_info >= (3, 10), "se necesita Python 3.10 o posterior"'

paso "2. Entorno de Python"
if [[ $USE_VENV -eq 1 ]]; then
  [[ -x "$VENV/bin/python" ]] || python3 -m venv "$VENV"
  PY="$VENV/bin/python"
else
  PY="$(command -v python3)"
fi
"$PY" -m pip install -q --upgrade pip
echo "python: $PY ($("$PY" -V))"

paso "3. torch y torchaudio ($([[ $GPU -eq 1 ]] && echo CUDA || echo CPU))"
if [[ $LOCK -eq 1 ]]; then
  echo "se instalan con el lock en el paso 4"
elif [[ $GPU -eq 1 ]]; then
  "$PY" -m pip install -q torch torchaudio
  echo "ojo: int8 solo funciona en CPU; en GPU corre el worker con --no-int8 (sonido a aprobar de nuevo)"
else
  "$PY" -m pip install -q torch torchaudio --index-url https://download.pytorch.org/whl/cpu
fi

paso "4. Bark, faster-whisper y monologos"
if [[ $LOCK -eq 1 ]]; then
  "$PY" -m pip install -q -r "$ROOT/requirements/servidor-cpu.lock.txt"
  "$PY" -m pip install -q --no-deps -e "$ROOT"
else
  "$PY" -m pip install -q -e "$ROOT[servidor,dev]"
fi

if [[ $MODELS -eq 1 ]]; then
  paso "5. Modelos (Bark texto grande + coarse/fine chicos + encodec; whisper base.en y small.en; ~8 GB)"
  "$PY" "$ROOT/scripts/descargar_modelos.py"
else
  paso "5. Modelos: omitidos (--sin-modelos). Bájalos luego con: $PY scripts/descargar_modelos.py"
fi

paso "6. Prueba de import"
"$PY" -c "import bark, faster_whisper, num2words, monologos; print('listo: bark, faster-whisper y monologos importan')"

cat <<EOF

Instalado. Para usarlo:
  export MONOLOGOS_PY="$PY"
  cd "$ROOT"
  PYTHONPATH=src \$MONOLOGOS_PY tools/clip_worker.py --voice examples/vesper/voces/daniel_004_corta.npz
Instrucciones para la IA que escribe y revisa: AGENTS.md. Instalación y Kaggle/Docker: docs/instalar_servidor.md.
EOF
