#!/usr/bin/env bash
# Docker entrypoint: download the models into the /modelos volume the first time, then run the command
# (by default the clip worker with Daniel's anchor voice). Any other command runs as given:
#   docker run ... vesper bash        docker run ... vesper python tools/clip_qa.py ...
set -euo pipefail
cd /app
if [[ ! -f "${XDG_CACHE_HOME:-$HOME/.cache}/suno/bark_v0/text_2.pt" ]]; then
  echo "primera vez: descargando los modelos (~8 GB) en /modelos…"
  python scripts/descargar_modelos.py
fi
if [[ $# -eq 0 ]]; then
  set -- python tools/clip_worker.py --voice examples/vesper/voces/daniel_004_corta.npz
fi
exec "$@"
