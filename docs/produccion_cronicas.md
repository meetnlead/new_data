# Producción de crónicas cortas (Vesper, sesión 01 en adelante)

Cómo se produce cada clip de voz, qué hace cada archivo y qué aprendimos con los clips 001–031. El comando del día a
día es `/cronica` (`.claude/skills/cronica/SKILL.md`): una vuelta escribe, graba, revisa y entrega un clip de 12 a
14 s y luego espera el visto bueno.

## El flujo
1. **Escritura:** Claude escribe el clip en `examples/vesper/s01/clips.jsonl` (una línea JSON por clip), siguiendo
   `escaleta.md` (qué toca) y `libro.md` (reglas, voz, hechos ya contados, palabras gastadas).
2. **Voz:** `tools/clip_worker.py` corre en segundo plano en el contenedor con Bark cargado. Ve la línea nueva o
   editada y la graba en una sola toma: modelo de texto grande y modelos coarse/fine chicos, a 0.85/0.7/0.5 (base desde el 032) salvo que el
   clip diga otra cosa.
   - **Control de calidad por toma:** whisper `base.en` la transcribe. Si la transcripción no coincide o la duración no
     cuadra, la regraba con otra semilla, hasta 2 veces.
   - **Salida:** `out/vesper_s01/vesper_s01_<NNN>_<hora>[_<voz>].wav`, en 48 kHz, 24 bits y −19 LUFS, con 0,25 s de
     silencio al inicio y 0,6 s al final. Una fila por toma en `registro.csv`. La historia de Bark de la toma queda en
     `voces/<archivo>.npz`.
3. **Revisión:** `tools/clip_qa.py` transcribe con whisper `small.en` y mide el WER (sin contar números escritos en
   cifras ni muletillas), las palabras por minuto, la pausa más larga y el pico.
4. **Entrega:** el WAV va por el chat. El usuario lo aprueba o pide cambios. Si lo aprueba, se actualiza `libro.md`
   y se guarda en git.

## Campos de un clip
| Campo | Qué es |
|---|---|
| `index`, `met` | Número correlativo y hora de misión `HHH:MM`. Los dos van en el nombre del archivo |
| `stage`, `title` | Tipo (situación, evento, problema, reflexión, obstáculo, recuerdo) y título de trabajo |
| `speaker` | Vacío = Daniel. Si no, una voz de `voices:` en `examples/vesper/vesper.yaml` |
| `tts` | Opciones solo para este clip: `text_temp`, `coarse_temp`, `fine_temp`, `take` (1, 2… = otra toma con otras semillas) |
| `paragraphs` | Un párrafo con `text`, `emotion` e `intensity` |

## Opciones del worker
| Opción | Para qué |
|---|---|
| `--start N` / `--only N …` | Grabar desde el clip N / solo esos clips |
| `--voice <npz>` | Voz ancla (experimental): una toma aprobada como referencia de timbre y cadencia. En la prueba, 2 de 3 intentos salieron como balbuceo y el control de calidad los descartó: cuesta reintentos |
| `--int8` | Cuantización int8 en CPU. Con el clip 004 bajó de unos 70 a 31 s por intento (unas 4 veces más rápido) y dio 0 % de WER. **Aprobada por el usuario: es el modo por defecto** (`--no-int8` para desactivarla) |
| `--head/--tail` | Silencio antes y después de la voz, para editar en Ableton |
| `--max-chars 230`, `--max-sentences 8` | Un clip de 12–14 s entra en una sola toma de Bark |

## Voz ancla (`examples/vesper/voces/`)
Son historias de Bark sacadas de la toma A del clip 004, la que dio la naturalidad y la risa espontánea que busca el
usuario. Se usan con `--voice examples/vesper/voces/<archivo>.npz`.

| Archivo | Prueba con int8, 6 textos | Nota |
|---|---|---|
| `daniel_004_completa.npz` (7,5 s) | 3 de 6 bien a la primera, con 2 balbuceos | Más continuidad de cadencia |
| `daniel_004_corta.npz` (los últimos 3,4 s) | 4 de 6 bien a la primera, sin balbuceos (los 2 restantes son errores menores de transcripción) | Más confiable |

- Una voz ancla **nunca** debe decir su propio texto: Bark repite la grabación de referencia (el clip 004 con su propia
  ancla falló 3 de 3 veces).
- Con ancla, cada toma tarda más o menos el doble que con el preset: unos 60–130 s por clip contra unos 35.

## Lecciones de los clips 001–031
- **Dorita** sonaba robótica: queda fuera hasta que la voz sea natural.
- **"Mission hour …" o "Dorita..." al inicio** se trababan. Funciona "<tiempo> into the mission." y el nombre al
  final de una frase.
- **Las muletillas ("uh", "um") son bienvenidas:** el piloto piensa en voz alta. El control de calidad no las cuenta
  como error. Antes provocaban regrabaciones inútiles.
- **El control de duración** cuenta los números, las pausas `...` y las etiquetas. Antes una cuenta regresiva lenta se
  regrababa por "demasiado larga".
- **Un clip partido en dos generaciones** corta la entonación. Hay que escribirlo para una sola toma: menos de 220
  caracteres.
- **Kaggle no conviene para clips cortos:** preparar cada corrida cuesta unos 2 minutos. La CPU local, con el modelo ya
  cargado, tarda entre 1 y 3 minutos por clip.
- **Referencia de tono:** el astronauta de *Ad Astra*. Simple, técnico, plano; la emoción va por debajo.

## Entorno
En un chat nuevo el entorno "new_data" deja Bark y whisper instalados en `/opt/monologos/venv` y los modelos ya
descargados. Sin ese entorno:
```bash
python3 -m venv /opt/monologos/venv && P=/opt/monologos/venv/bin/pip
$P install torch --index-url https://download.pytorch.org/whl/cpu
$P install "suno-bark @ git+https://github.com/suno-ai/bark.git" faster-whisper num2words soundfile pyloudnorm
$P install -e .
```
Los modelos (unos 5 GB) se descargan en la primera grabación.

## Llevar los audios a Ableton (Live 11)
- Agrega en **Places** la carpeta donde guardas los WAV: los clips nuevos aparecen en el navegador.
- Mientras la carpeta "claude files" no aparezca disponible para sesiones en la nube (Remote Control en la app de
  Claude de Windows), los WAV llegan por el chat.
