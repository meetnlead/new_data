---
name: cronica
description: Write, voice and deliver the next short radio chronicle (one 12-14 s clip) of the Vesper sessions, then wait for the user's approval. Use when the user types /cronica, "siguiente crónica", "rehacer N", or asks for the next clip of Vesper.
---

# /cronica — una crónica de Vesper por vuelta

**Sigue `AGENTS.md` (raíz del repo): ahí está el ciclo completo y las reglas del texto, para cualquier IA.** Esta skill
solo agrega lo propio de Claude Code.

Argumentos: sin argumento → el clip siguiente · `rehacer N [nota]` → reescribir o regrabar el clip N ·
`voz <speaker>` → el próximo clip lo dice otra voz de la tabla `voices:` (por ejemplo `meridian`).

## Específico de Claude Code
- `PY=${MONOLOGOS_PY:-/opt/monologos/venv/bin/python}` (el entorno "new_data" lo instala en `/opt/monologos/venv`; en
  otro servidor, `scripts/instalar_servidor.sh`). Si no existe, díselo al usuario y sigue `docs/instalar_servidor.md`.
- Espera la toma (paso 3) con `run_in_background`, no con un bucle de esperas cortas.
- Muestra el WAV con `SendUserFile` (paso 4) y termina la vuelta esperando su visto bueno.
- Commits con las líneas de atribución que indique el sistema.
