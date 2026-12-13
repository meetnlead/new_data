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

## Llevar los audios a Ableton Live 12 (entrada de línea)
> **Desde el 13 de diciembre: Ableton graba siempre.** Armas la pista de línea (entrada Ext. In 1 = "CABLE Output",
> monitor Off) y pulsas Record una vez. El panel ya no toca Live: con Iniciar envía cada transmisión nueva por el
> cable, una tras otra con 3 s de silencio, a medida que llegan; Detener corta el sonido. VesperLinea ya no es
> necesario. La historia que suena la define `serie.json` en la rama de entregas (hoy: `umbral`). Lo de abajo
> describe la versión anterior, en la que el panel pulsaba Grabar.

Cada clip aprobado entra solo en Live, **como una entrada de línea real**: suena por un cable de audio virtual y Live
lo graba en una pista armada.

```
chat (nube)                 GitHub                        tu PC (cada minuto)                    Ableton Live 12
entregar.py N  ──push──▶  rama audio-entregas  ──pull──▶  actualizar.bat → linea.py  ──▶  VB-Cable ──▶ "Daniel · línea"
                          (solo WAV + manifiesto)           (tarea "Vesper sync")      VesperLinea pulsa Grabar
```

- **`tools/entregar.py N`** (nube):
  - copia el WAV aprobado a la rama huérfana `audio-entregas` (worktree en `.audio-entregas/`) y actualiza
    `vesper_s01/manifest.json`: clip, archivo, hora, ítem de la escaleta, duración y versión (hash del WAV);
  - copia allí también los archivos del PC (`linea.py`, `actualizar.bat`, `VesperLinea/`), así se actualizan solos;
  - el audio **nunca** entra en la rama de trabajo.
- **`tools/ableton/instalar.ps1`** (PC, una vez): uv, AbletonMCP (Remote Script + Claude Desktop, con telemetría y
  dataset apagados), VesperLinea, VB-Cable, el clon de `audio-entregas` en `D:\abl_pro\b1ler files\vesper_entregas` y
  la tarea programada "Vesper sync" (cada minuto, con la sesión de Windows abierta, sin ventana).
- **`actualizar.bat`** (tarea "Vesper sync", cada minuto): ya no graba; solo se asegura de que el panel esté abierto.
- **`linea.py`** (lo usa el panel tras Iniciar): si Live no responde, lo muestra y reintenta. Si responde:
  - prepara la pista "Daniel · línea" (entrada Ext. In 1, armada, monitor Off, 60 BPM: 1 beat = 1 s);
  - por cada clip pendiente, en orden: VesperLinea pone el cursor al final de lo grabado + 1,5 s (4 s y un locator si
    empieza un ítem nuevo de la escaleta) y pulsa Grabar; `linea.py` reproduce el WAV en "CABLE Input"; al terminar,
    VesperLinea para;
  - anota lo grabado en `colocados.json`. Un clip rehecho (versión nueva) se graba otra vez al final.
  - `actualizar.bat --prueba` graba un tono de 2 s para probar la línea.
- **Panel local `http://127.0.0.1:8765`** (`tools/ableton/panel.py`, acceso "Vesper" en el Escritorio): **la única
  llave**. Arranca siempre en *Detenido*.
  - **Iniciar:** el gestor sincroniza la rama cada 30 s y graba por la línea todo lo pendiente.
  - **Detener:** corta el sonido y la grabación al instante; el clip cortado no se marca y se graba completo en el
    próximo Iniciar (borra el trozo en Live si quieres).
  - Entregar clips desde el chat **no** los hace sonar.
  - Solo escucha en 127.0.0.1 y solo acepta los botones desde su propia página.
- **VesperLinea** (`tools/ableton/VesperLinea/`): Remote Script propio, puerto 9878. Existe porque AbletonMCP no puede
  pulsar Grabar en el Arrangement. AbletonMCP sigue instalado para pedirle cosas a Claude Desktop (mezcla, efectos).

### Ajustes de Live (una vez)
- Settings → Link, Tempo & MIDI → Control Surface: fila 1 **AbletonMCP**, fila 2 **VesperLinea** (Input/Output: None).
- Settings → Audio: **Driver Type MME/DirectX**, Input **CABLE Output (VB-Audio Virtual Cable)**, Output tu interfaz,
  48 000 Hz. Con ASIO, Live usa un solo dispositivo para entrar y salir y no puede leer el cable.
- Settings → Record, Warp & Launch: **Count-In None**.
- Requiere Live 12.

### Problemas frecuentes
| Síntoma | Causa y arreglo |
|---|---|
| El panel no abre | Espera un minuto (la tarea lo arranca) o corre `actualizar.bat` |
| El panel dice "Live no responde" | Live cerrado, o VesperLinea no está elegido en Control Surface |
| `no input called 'Ext. In'` | La pista no ofrece entradas externas: revisa Settings → Audio → Input Device |
| La pista graba silencio | Input Device no es "CABLE Output", o la entrada de la pista no es Ext. In 1 |
| Suena entrecortado | Sube el Buffer Size en Settings → Audio (MME necesita 512 o más) |
| No pasa nada | ¿Pulsaste Iniciar en el panel? Revisa `vesper_sync.log` en la carpeta de entregas y la tarea "Vesper sync" en el Programador de tareas |

### Stop: borrar el audio de la nube
`python tools/entregar.py --purge` lista lo que se borraría; con `--si` borra la rama remota `audio-entregas`, su
worktree y los WAV de `out/`. Pide confirmación al usuario antes de usar `--si`. En git quedan solo los textos; lo
grabado vive en el proyecto de Ableton (usa "Collect All and Save") y en la carpeta de entregas del PC.
