---
name: cronica
description: Write, voice and deliver the next short radio chronicle (one 12-14 s clip) of the Vesper sessions, then wait for the user's approval. Use when the user types /cronica, "siguiente crónica", "rehacer N", or asks for the next clip of Vesper.
---

# /cronica — una crónica de Vesper por vuelta

Una vuelta = **un clip de 12 a 14 s**, escrito por ti (Claude), grabado con Bark en este contenedor, revisado y entregado.
Luego **te detienes y esperas el visto bueno del usuario**. No escribas el clip siguiente sin aprobación.

Argumentos: sin argumento → el clip siguiente · `rehacer N [nota]` → reescribir o regrabar el clip N ·
`voz <speaker>` → el próximo clip lo dice otra voz de la tabla `voices:` (por ejemplo `meridian`).

Habla con el usuario en español. Los clips se escriben en inglés.

## Archivos
- `examples/vesper/s01/escaleta.md` — el mapa de la sesión (qué toca después, tipo y pista del misterio).
- `examples/vesper/s01/libro.md` — reglas, voz de Daniel, hechos ya contados, palabras gastadas y ajustes de voz.
  **Léelo entero antes de escribir.**
- `examples/vesper/s01/clips.jsonl` — una línea JSON por clip, la fuente de verdad.
- `docs/produccion_cronicas.md` — el proceso completo y las lecciones aprendidas.
- Salida: `out/vesper_s01/` (WAV para Ableton y `registro.csv`). `out/` no está en git.

## 1. Preparar (una vez por chat)
```bash
PY=${MONOLOGOS_PY:-/opt/monologos/venv/bin/python}; $PY -c "import bark, faster_whisper, monologos" && echo listo
pgrep -f clip_worker.py || (cd "$(git rev-parse --show-toplevel)" && PYTHONPATH=src nohup $PY tools/clip_worker.py \
    --start <primer clip pendiente> --voice examples/vesper/voces/daniel_004_corta.npz > /tmp/clip_worker.log 2>&1 &)
```
- Si el venv no existe, el entorno no tiene el script de instalación: díselo al usuario y sigue `docs/produccion_cronicas.md`.
- La voz ancla y la temperatura base vigentes están en `libro.md`, en "Ajustes de voz". Úsalas.
- El worker usa int8 por defecto (aprobado por el usuario: unas 4 veces más rápido, sin pérdida audible). Vigila
  `clips.jsonl`, graba cada clip nuevo o editado y tarda unos 15 s en cargar.

## 2. Escribir el clip
Lee la escaleta, el libro y los tres últimos clips de `clips.jsonl`. Después agrega **una** línea:
```json
{"index": N, "met": "HHH:MM", "stage": "<tipo>", "title": "...", "speaker": "", "tts": {"text_temp": 0.85, "coarse_temp": 0.7, "fine_temp": 0.5},
 "paragraphs": [{"text": "...", "emotion": "<emoción>", "intensity": 0.5}]}
```
Reglas para el texto:
- **12 a 14 s:** de 26 a 34 palabras y como máximo 220 caracteres, todo en un párrafo. Así cabe en una sola toma de Bark.
- **Una sola idea**, que avanza el tiempo de misión respecto del clip anterior. Nunca repitas un hecho del libro.
- **Voz de Daniel:** el astronauta contemplativo de *Ad Astra*. Calmo, plano, simple, técnico; informa antes de sentir.
- **Dorita:** no se nombra hasta que el usuario lo autorice (la voz todavía no la dice con naturalidad).
- **Números en letras.** Nada de siglas ni de exclamaciones.
- **Curva tonal, para que suene humano.** Úsala con medida, no todo a la vez:
  - `...` para una pausa corta y `—` para un corte o una autocorrección ("I— I checked.").
  - "uh" o "um", como máximo uno, antes de un dato o de una decisión.
  - Una frase que se apaga, o un arranque en falso.
  - MAYÚSCULAS en una sola palabra para el énfasis.
  - Una etiqueta como máximo: `[sighs]`, `[clears throat]`, `[laughs]` o `[gasps]`.
- **Apertura que Bark lee bien:** "<tiempo> into the mission." o un dato directo. Evita "Mission hour…" al inicio.
- `emotion` e `intensity` tienen que acompañar lo que pasa. La base es calm/wistful; la tensión sube con las pistas.

Valida la línea (`PYTHONPATH=src python -m pytest -q tests/test_clips.py`) y guarda el archivo: el worker empieza solo.

## 3. Esperar la toma
```bash
until grep -q "clip N ->" /tmp/clip_worker.log || grep -q Traceback /tmp/clip_worker.log; do sleep 5; done
grep -E "clip N |segment N" /tmp/clip_worker.log
```
Corre esto en segundo plano (`run_in_background`) y no lo repitas en un bucle de esperas cortas.
Con int8 tarda alrededor de 30 a 60 s por intento. Si el log dice "split into N generations", acorta el texto.

## 4. Control de calidad y entrega
```bash
$PY tools/clip_qa.py out/vesper_s01 examples/vesper/s01/clips.jsonl N   # transcripción, WER, ritmo, pausas, picos
ffmpeg -y -loglevel error -i out/vesper_s01/<archivo>.wav -b:a 192k <scratchpad>/<archivo>.mp3
```
(`clip_qa.py` revisa los archivos `*_[ab].wav` de una carpeta: si hace falta, copia el WAV a una carpeta temporal con
el sufijo `_a`.)
- **Si la transcripción muestra una palabra cambiada o perdida que importa** (un nombre, un dato), pide otra toma:
  sube `"take"` en el `tts` del clip (1, 2, …) o cambia la puntuación. Que la palabra sea rara no es un defecto.
- **Envía el WAV con `SendUserFile`.** Agrega una línea con la hora de misión, el tipo, qué aporta, las marcas que usaste
  y los números (duración, tiempo de grabación, WER).
- Pide su visto bueno. **Aquí termina la vuelta.**

## 5. Después de la respuesta del usuario
- **Si lo aprueba:**
  - Agrega el clip a `libro.md`: el hecho nuevo, las palabras o imágenes que quedan gastadas y la fila de "Ajustes de voz".
  - Si cubrió un ítem, márcalo en la escaleta.
  - **Entrégalo:** `$PY tools/entregar.py N` (sube el WAV a la rama `audio-entregas`). Entregar **no** lo hace sonar.
- **Emisión a Ableton, solo cuando el usuario lo pida:** "emite" → `$PY tools/entregar.py --emitir` (el PC reproduce
  por la línea lo pendiente); "detente" → `$PY tools/entregar.py --detener` (para antes del clip siguiente). Nunca
  actives la emisión por tu cuenta.
  - Haz commit y push a la rama de trabajo.
- **Si pide cambios:** edita esa línea de `clips.jsonl` (el texto, `tts` o `emotion`). El worker la vuelve a grabar sola.
  Vuelve al paso 3.
- **Si quiere esa toma como voz ancla:** reinicia el worker con `--voice out/vesper_s01/voces/<archivo>.npz` y anótalo
  en "Ajustes de voz".


## Stop
Si el usuario dice "stop" (fin de la producción): corre `$PY tools/entregar.py --purge`, muéstrale la lista y **pide
confirmación**. Solo con su sí, `$PY tools/entregar.py --purge --si`: borra la rama `audio-entregas` y los WAV de
`out/`. Los textos quedan en git.
