# Instalar el servidor de producción en otro servicio

El **servidor** escribe (la IA), graba (Bark en CPU, int8) y revisa (Whisper), y entrega los clips aprobados a la rama
git `audio-entregas`. El **panel** (Iniciar / Detener) y la entrada de línea a Ableton corren en **tu PC**, no en el
servidor: el PC ya se instaló con `tools/ableton/instalar.ps1` y no necesita cambios.

> Estado: este script y el Dockerfile **todavía no se probaron** fuera del entorno donde se grabaron los clips
> 001–032. Las versiones exactas de ese entorno están en `requirements/servidor-cpu.lock.txt` (opción `--lock`).

## Requisitos
| | Mínimo | Notas |
|---|---|---|
| CPU | 4 núcleos | Con 4 núcleos e int8, un clip de 12–14 s tarda alrededor de 1 min con la voz ancla |
| RAM | 16 GB recomendados | El modelo de texto grande de Bark ocupa varios GB en memoria |
| Disco | ~10 GB libres | ~8 GB de modelos más dependencias (torch para CPU) |
| Python | 3.10 o posterior | Probado con 3.13 |
| Sistema | Linux con git, ffmpeg y libsndfile | El script los instala si corre como root con apt |

**Red** (para instalar y descargar modelos): `github.com` y `codeload.github.com` (Bark), `huggingface.co` y sus CDN
(`cdn-lfs.hf.co`, `us.aws.cdn.hf.co`, `cas-bridge.xethub.hf.co`: modelos de Bark y Whisper),
`download.pytorch.org` (torch para CPU), `dl.fbaipublicfiles.com` (EnCodec) y el registro de PyPI.

## Opción 1 — cualquier Linux (VM en la nube)
```bash
git clone https://github.com/meetnlead/new_data.git && cd new_data
git checkout claude/servidor-portable   # o la rama donde esté este archivo
bash scripts/instalar_servidor.sh        # --lock para las versiones exactas; --sin-modelos para bajarlos luego
export MONOLOGOS_PY="$PWD/.venv/bin/python"
```
Lo que hace, en orden: paquetes del sistema → venv `.venv` → torch y torchaudio para CPU → `pip install -e
".[servidor,dev]"` (Bark desde GitHub, faster-whisper, num2words) → modelos (`scripts/descargar_modelos.py`: Bark
texto grande + coarse/fine chicos + EnCodec + tokenizador; Whisper `base.en` y `small.en`) → prueba de import.
Se puede correr de nuevo: salta lo que ya está.

Para mover los modelos a otro disco: `export XDG_CACHE_HOME=/datos/cache HF_HOME=/datos/hf` antes de instalar y de usar.

## Opción 2 — Kaggle (o Colab)
En un notebook con **Internet activado** (Settings → Internet on) y el token de GitHub guardado como secreto
`GITHUB_TOKEN` (*Add-ons → Secrets*):
```python
import os
from kaggle_secrets import UserSecretsClient
os.environ["GITHUB_TOKEN"] = UserSecretsClient().get_secret("GITHUB_TOKEN")
```
```bash
!git clone -b claude/servidor-portable https://$GITHUB_TOKEN@github.com/meetnlead/new_data.git
%cd new_data
!XDG_CACHE_HOME=/kaggle/working/cache HF_HOME=/kaggle/working/hf bash scripts/instalar_servidor.sh --sin-venv
```
- `--sin-venv` usa el Python del notebook e instala torch para CPU encima del que trae (usa `--gpu` para conservar CUDA).
- El token nunca se escribe en el notebook: se lee del secreto (ver "Credenciales").
- Kaggle tiene GPU, pero el estándar aprobado es **CPU con int8**. En GPU (`--gpu`, worker con `--no-int8`) el sonido
  cambia y habría que aprobarlo de nuevo por oído.

## Opción 3 — Docker
```bash
docker build -t vesper .                                  # --build-arg CON_MODELOS=1 mete los modelos en la imagen
docker run -it -v vesper-modelos:/modelos \
  -v "$PWD/examples:/app/examples" -v "$PWD/out:/app/out" vesper
```
- La primera vez descarga los modelos al volumen `vesper-modelos` (~8 GB); las siguientes arranca directo.
- Sin comando, corre el worker con la voz ancla de Daniel. Otro comando: `docker run … vesper bash`.

## Credenciales para entregar
`tools/entregar.py` hace `git push` a la rama `audio-entregas`, así que el servidor necesita permiso de escritura en
el repo: un **token de GitHub de acceso fino** (solo este repo, permiso *Contents: read and write*) o una **deploy key**
con escritura. Guárdalo en los secretos del servicio (Kaggle Secrets, variables cifradas de la VM), **nunca** en el repo.

## La IA que escribe
Cualquier modelo capaz de escribir y correr comandos: debe leer **`AGENTS.md`**, que tiene el ciclo completo (escribir
→ grabar → revisar → aprobación → entregar) y las reglas del texto. Claude Code además tiene la skill `/cronica`.

## Conexión con el PC
Ninguna configuración nueva: el panel de tu PC baja `audio-entregas` al pulsar Iniciar, venga de donde venga.
