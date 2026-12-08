# AGENTS.md — instrucciones para cualquier IA que trabaje en este repo

Este repo produce **crónicas de radio cortas** para un audiodrama: una IA escribe cada clip, **Bark** lo graba en CPU,
**Whisper** lo revisa y el clip aprobado viaja al PC del usuario, donde entra en **Ableton Live 12** como una entrada
de línea. Lo puede manejar cualquier modelo capaz de escribir, revisar y correr comandos: Claude, GPT, Gemini, Llama…

Habla con el usuario en **español**. Los clips se escriben en **inglés**.

## Quién hace qué
| Rol | Quién | Dónde |
|---|---|---|
| Escribir cada clip | **Tú, la IA** | `examples/vesper/s01/clips.jsonl` |
| Voz | Bark (texto grande + coarse/fine chicos, int8, 0.85/0.7/0.5, voz ancla) | servidor, `tools/clip_worker.py` |
| Control de calidad | Whisper (`base.en` por toma, `small.en` en la revisión) + tú | servidor, `tools/clip_qa.py` |
| Entrega | `tools/entregar.py` → rama git `audio-entregas` | servidor → GitHub |
| Grabar en Ableton | El panel local `http://127.0.0.1:8765` (Iniciar / Detener), VesperLinea, VB-Cable | **PC del usuario** |
| Dirección y aprobación | **El usuario** | — |

Tú **nunca** haces sonar nada en Ableton: eso lo decide el usuario con el panel de su PC.

## Instalar (una vez por servidor)
`bash scripts/instalar_servidor.sh` (o Docker): ver `docs/instalar_servidor.md`. Al terminar imprime la ruta de Python;
expórtala como `MONOLOGOS_PY`. En los comandos de abajo, `PY=${MONOLOGOS_PY:-python}` y todo corre desde la raíz del
repo con `PYTHONPATH=src`.

## Fuentes que lees antes de escribir
- `docs/ventana_de_contexto.md` — la biblia de la historia (personajes, misterio, los nueve días de vuelo).
- `examples/vesper/s01/escaleta.md` — los 53 ítems en orden: qué toca, de qué tipo y qué pista del misterio.
- `examples/vesper/s01/libro.md` — reglas fijas, voz de Daniel, hechos ya contados, palabras gastadas y "Ajustes de voz"
  (la voz ancla y las temperaturas vigentes). **Léelo entero antes de escribir.**
- Los tres últimos clips de `examples/vesper/s01/clips.jsonl` (una línea JSON por clip: la fuente de verdad).
- `docs/produccion_cronicas.md` — el proceso completo y las lecciones aprendidas.

## El ciclo de un clip (uno por vuelta, con aprobación)
### 1. Preparar el worker (una vez por sesión)
```bash
pgrep -f clip_worker.py || PYTHONPATH=src nohup $PY tools/clip_worker.py --start <primer clip pendiente> \
    --voice examples/vesper/voces/daniel_004_corta.npz > /tmp/clip_worker.log 2>&1 &
```
Carga Bark en unos 15–20 s, vigila `clips.jsonl` y graba cada línea nueva o editada (int8 por defecto, aprobado).

### 2. Escribir el clip
Agrega **una** línea a `clips.jsonl`:
```json
{"index": N, "met": "HHH:MM", "stage": "<tipo>", "title": "...", "speaker": "", "tts": {"text_temp": 0.85, "coarse_temp": 0.7, "fine_temp": 0.5},
 "paragraphs": [{"text": "...", "emotion": "<emoción>", "intensity": 0.5}]}
```
**Reglas del texto:**
- **12 a 14 s:** de 26 a 34 palabras y como máximo 220 caracteres, en un solo párrafo (una sola toma de Bark).
- **Una sola idea**, que avanza el tiempo de misión. Nunca repitas un hecho ni una palabra gastada del libro.
- **Voz de Daniel:** el astronauta contemplativo de *Ad Astra*. Calmo, plano, simple, técnico; informa antes de sentir.
- **Dorita no se nombra** hasta que el usuario lo autorice.
- **Números en letras.** Sin siglas ni exclamaciones.
- **Curva tonal**, con medida: `...` pausa corta; `—` corte o autocorrección ("I— I checked."); como máximo un "uh" o
  "um" antes de un dato o una decisión; una frase que se apaga o un arranque en falso; MAYÚSCULAS en una sola palabra;
  como máximo una etiqueta: `[sighs]`, `[clears throat]`, `[laughs]` o `[gasps]`.
- **Apertura que Bark lee bien:** "<tiempo> into the mission." o un dato directo. Evita "Mission hour…" al inicio.
- `emotion` e `intensity` acompañan lo que pasa: base calm/wistful; la tensión sube con las pistas.

Valida con `PYTHONPATH=src $PY -m pytest -q tests/test_clips.py`. Al guardar el archivo, el worker empieza solo.

### 3. Esperar la toma
```bash
until grep -q "clip N ->" /tmp/clip_worker.log || grep -q Traceback /tmp/clip_worker.log; do sleep 5; done
```
Con int8 tarda unos 30–60 s por intento. Si el log dice "split into N generations", acorta el texto.

### 4. Revisar y mostrar
```bash
$PY tools/clip_qa.py <carpeta con el WAV renombrado *_a.wav> examples/vesper/s01/clips.jsonl N
```
- Si la transcripción cambia o pierde una palabra que importa (un nombre, un dato), pide otra toma: sube `"take"` en el
  `tts` del clip o cambia la puntuación. Una palabra rara no es un defecto.
- Envía el WAV (`out/vesper_s01/…`) al usuario por el canal que tenga tu plataforma, con una línea: hora de misión,
  tipo, qué aporta, marcas usadas, duración, tiempo de grabación y WER.
- Pide su visto bueno. **Aquí termina la vuelta: no escribas el clip siguiente sin aprobación.**

### 5. Según la respuesta
- **Aprobado:**
  1. Anota en `libro.md` el hecho nuevo, las palabras o imágenes gastadas y la fila de "Ajustes de voz".
  2. Entrega: `$PY tools/entregar.py N` (sube el WAV a `audio-entregas`; **no** lo hace sonar).
  3. Commit y push de los textos a la rama de trabajo. El audio nunca entra en git fuera de `audio-entregas`.
- **Cambios:** edita esa línea de `clips.jsonl` (texto, `tts` o `emotion`); el worker la regraba sola. Vuelve al paso 3.
- **Nueva voz ancla:** reinicia el worker con `--voice <archivo>.npz` y anótalo en "Ajustes de voz".

## Stop (fin de la producción)
`$PY tools/entregar.py --purge` lista lo que se borraría. **Pide confirmación al usuario**; solo con su sí,
`$PY tools/entregar.py --purge --si` borra la rama `audio-entregas` y los WAV de `out/`. Los textos quedan en git.

## Nunca
- Escribir varios clips sin aprobación, nombrar a Dorita sin permiso o activar sonido en el PC del usuario.
- Subir credenciales (tokens de GitHub, de APIs) al repo.
- Borrar audio, ramas o archivos sin confirmación.
