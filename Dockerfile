# Production server for the Vesper chronicles: Bark on CPU (int8) + Whisper QA. Not the panel: that runs on the PC
# with Ableton. Models (~8 GB) live in the /modelos volume and download on the first start, unless baked in with
#   docker build --build-arg CON_MODELOS=1 -t vesper .
# Run:
#   docker build -t vesper .
#   docker run -it -v vesper-modelos:/modelos -v "$PWD/examples:/app/examples" -v "$PWD/out:/app/out" vesper
# More: docs/instalar_servidor.md
FROM python:3.13-slim

RUN apt-get update -qq \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends git ffmpeg libsndfile1 \
 && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    XDG_CACHE_HOME=/modelos/cache \
    HF_HOME=/modelos/hf \
    TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1 \
    PYTHONPATH=/app/src \
    PATH=/opt/venv/bin:$PATH \
    MONOLOGOS_PY=/opt/venv/bin/python

WORKDIR /app
COPY . /app
RUN bash scripts/instalar_servidor.sh --venv /opt/venv --sin-modelos

ARG CON_MODELOS=0
RUN if [ "$CON_MODELOS" = "1" ]; then python scripts/descargar_modelos.py; fi

VOLUME ["/modelos"]
ENTRYPOINT ["bash", "scripts/docker_entrypoint.sh"]
