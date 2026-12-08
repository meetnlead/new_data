# monologos — monólogos infinitos para audionovelas y podcasts

A partir de un **contexto** (tópico, escenario, elementos narrativos y un personaje), un LLM escribe un monólogo
**que no termina nunca** y un modelo de voz expresivo (Bark por defecto) lo convierte en **WAVs listos para Ableton**,
con marcadores y subtítulos para orientarte en el arreglo.

```
contexto.yaml ─► [1. GUION] LLM (Ollama) ─► script.jsonl (editable) ─► [2. VOZ] Bark / Chatterbox ─► WAVs + marcadores ─► Ableton
                 memoria: ventana + resumen rodante                     troceo, control de calidad, normalización
                 "deriva": incoherencia creciente como recurso          reanudable si se corta la sesión
```

- **No aleatorio**: cada segmento se escribe con el contexto completo, un resumen de lo dicho, los hechos establecidos y
  las últimas palabras. Los elementos narrativos se rotan para que todos aparezcan.
- **Infinito**: la memoria está acotada (últimos párrafos + resumen que se reescribe), así que no se desborda nunca.
- **Deriva** (`drift`): la pérdida de coherencia en sesiones largas se usa como recurso narrativo. Va de lúcido (0) a
  "disolviéndose" (1) a lo largo de los minutos que elijas.
- **Emoción por párrafo**: el LLM etiqueta cada párrafo con una emoción e intensidad; cada motor de voz la traduce a sus
  controles. Puedes cambiar de motor sin rehacer el guion.
- **Guion y voz separados**: lees/editas el texto antes de gastar GPU; si editas un párrafo, solo se re-sintetiza ese trozo.

## Instalar en otro servidor
Todo lo necesario para producir (Bark en CPU con int8, Whisper para revisar, el worker y las entregas) se instala con
`bash scripts/instalar_servidor.sh` en cualquier Linux, en Kaggle (`--sin-venv`) o con el `Dockerfile`. Guía:
[`docs/instalar_servidor.md`](docs/instalar_servidor.md). La IA que escriba (Claude u otra) sigue
[`AGENTS.md`](AGENTS.md). El panel de Ableton corre en tu PC: [`docs/produccion_cronicas.md`](docs/produccion_cronicas.md).

## Dónde corre cada cosa

Tu PC (Windows, NVIDIA 2 GB) **no puede** correr los modelos expresivos (Bark pide ≥8 GB de VRAM). El reparto es:

| Dónde | Qué |
|---|---|
| **Kaggle** (gratis, ~30 h GPU/semana, 2× T4) | Guion con Ollama (GPU 0) + voz (GPU 1), en segundo plano hasta ~11 h por sesión |
| **Tu PC** | Ableton, revisar/editar el guion, y una vista previa opcional con `--tts dummy` (tono con el ritmo del texto) o `--tts kokoro` (CPU, poco expresivo) |

> Medido: Bark (modelos *small*) en una CPU de 4 núcleos tarda **~5,8 s por cada segundo de audio** (1 h de audio ≈ 6 h
> de cómputo), y la transcripción con Whisper confirmó que lo dicho coincide con el guion (WER ≈ 0,12). En una laptop sería
> aún más lento: por eso la producción va en GPU. La velocidad en T4 se mide en la Fase 0.
>
> Otras opciones investigadas: Colab gratis prohíbe servicios web/túneles (solo pruebas); Modal da ~30 USD/mes de
> créditos (plan B, útil si el podcast se monetiza: los términos de Kaggle hablan de uso personal/no comercial);
> NVIDIA no ofrece GPU gratis a individuos.

## Plan de trabajo

1. **Fase 0 — medir antes de decidir** → `notebooks/00_benchmark_fase0.ipynb` en Kaggle.
   El mismo texto con 6 emociones en Bark, Bark encadenado, Chatterbox (con la voz de Bark clonada) y opcionalmente Orpheus.
   Mide velocidad (RTF → horas de audio por semana en Kaggle), errores de pronunciación (Whisper/WER), estabilidad de la
   voz (embeddings) y VRAM; compara 3 LLMs; y genera una **prueba a ciegas** para que elijas por oído.
2. **Fase 1 — producción por lotes** → `notebooks/kaggle_produccion.ipynb`: guion + voz sin fin, se detiene solo antes
   del límite de Kaggle, ZIP descargable, reanudable en la sesión siguiente.
3. Fase 2 — calidad (QA con Whisper en producción, varios personajes, perfiles de deriva). Fase 3 — pseudo-vivo con buffer.

## Resultados medidos en Kaggle (T4)

Test rápido (`tools/quicktest_bark.py`): 3 muestras de ~25 s (melancolía, miedo, ternura), voz `v2/en_speaker_6`.
"RTF" = segundos de GPU por segundo de audio (menor es mejor; < 1 es más rápido que tiempo real). WER medido con Whisper.

| Configuración | RTF | VRAM | WER (melancolía / miedo / ternura) |
|---|---|---|---|
| Bark original completo | 4,7 | 5,0 GB | 0,06 / – / – |
| Bark original: semántico completo + coarse/fine *small* + tope de duración | 2,5 | 3,5 GB | 0,06 / 0,15 / 0,04 |
| `transformers` BarkModel **completo**, fp16, lote de 11 fragmentos | 1,3 | 4,2 GB | 0,06 / 0,43 / 0,09 |
| `transformers` BarkModel **small**, fp16, lote de 11 fragmentos | **0,50** | **2,0 GB** | **0,02 / 0,11 / 0,04** |

Conclusiones (decididas escuchando):
- **Configuración elegida (por defecto en `--tts bark`): Bark original "mixto"**. Usa el modelo de texto completo, que lleva la
  prosodia (pausas y entonación), y los modelos coarse/fine *small*, que solo aportan detalle acústico. Las temperaturas quedan
  fijas en 0,7 / 0,7 / 0,5, con 2 frases por fragmento y un tope de duración por fragmento. Va a RTF ~2,5 con 3,5 GB: casi el
  doble de rápido que Bark completo, sin pérdida audible.
- La versión `transformers` en fp16 y por lotes es ~5× más rápida, pero **aplana las pausas y la entonación**: se pierde
  naturalidad. Queda descartada para producción.
- Bajar la temperatura (0,5–0,6) no mejoró nada. El tono calmo y melancólico de la voz `v2/en_speaker_6` funciona bien incluso
  en pasajes de miedo.
- Para ganar velocidad sin tocar la calidad queda repartir el render entre las dos T4: un proceso por GPU, ×2 de rendimiento.

## Episodio 1: *Dear Dorita: The Vesper Logs*

Fase "ventana de contexto". Un piloto espacial le graba por radio a Dorita, de quien no sabemos quién es, el detalle de su viaje alrededor de la Luna:
24 h en 6 actos y 48 audios de 30 min. Biblia del relato: [`docs/ventana_de_contexto.md`](docs/ventana_de_contexto.md).
Contexto de producción: [`examples/vesper/vesper.yaml`](examples/vesper/vesper.yaml).

## Uso rápido

```bash
pip install -e .            # núcleo (sin modelos)
pip install -e ".[bark]"    # + Bark (en una máquina con GPU)
```

Prueba completa sin GPU ni LLM (LLM falso + tono en lugar de voz), útil para ver la estructura de salida:

```bash
monologos run examples/lighthouse.yaml --llm-provider fake --tts dummy --minutes 10
```

Con Ollama y Bark:

```bash
monologos script examples/lighthouse.yaml --segments 4      # solo el guion -> out/the-lighthouse-keeper/script.md
monologos render examples/lighthouse.yaml                   # voz del guion existente
monologos run    examples/lighthouse.yaml --max-hours 11    # guion + voz segmento a segmento (lo ideal en Kaggle)
```

Otros comandos:

| Comando | Para qué |
|---|---|
| `monologos voices ctx.yaml --tts bark` | Audición de las 10 voces Bark del idioma con una frase |
| `monologos export ctx.yaml` | Reconstruye `full_take.wav`, `markers.csv` y `subtitles.srt` |
| `monologos bench ctx.yaml --tts X` | Fase 0: voz de los párrafos de prueba + métricas |
| `monologos blind bench/` | Junta varios bench en una prueba a ciegas con planilla |
| `monologos score bench/blind` | Promedia tus notas por motor |

Opciones útiles: `--tts`, `--opt clave=valor` (opciones del motor), `--minutes 0` (sin fin), `--from/--to` (rango de
segmentos), `--force`, `--qa-whisper base.en` (verifica cada trozo transcribiéndolo), `--no-full-take`.

## Salida (para Ableton)

```
out/<titulo>/
  script.jsonl        guion (fuente de verdad; editable a mano)
  script.md           guion legible, con emoción e intensidad por párrafo
  segments/0001.wav   cada segmento, 48 kHz / 24-bit, normalizado a -19 LUFS (deja aire para la música)
  segments/0001.json  inicio/fin de cada párrafo, resultados del control de calidad
  full_take.wav       todo seguido, con pausas entre segmentos
  markers.csv         inicio de cada segmento (timecode), beat narrativo y primeras palabras
  subtitles.srt       un subtítulo por párrafo
  manifest.json       resumen de la sesión (duración, RTF, avisos)
  chunks/             caché de trozos de voz (solo para reanudar; no hace falta descargarla)
```

Arrastra `full_take.wav` (o los segmentos) a una pista de Ableton con el proyecto a 48 kHz y el warp apagado.
`markers.csv` te dice en qué minuto empieza cada segmento.

## El contexto (YAML)

Mira `examples/lighthouse.yaml`. Campos principales:

| Campo | Qué es |
|---|---|
| `title`, `topic`, `setting`, `tone` | La biblia de la historia |
| `narrative_elements` | Elementos que se rotan: uno se pone en juego en cada segmento |
| `rules` | Reglas que el LLM debe respetar ("nunca reveles qué pasó con el barco") |
| `character` | `name`, `persona`, `speaking_style`, `voice` (preset de Bark, p. ej. `v2/en_speaker_6`), `voice_ref` (WAV a clonar, Chatterbox) |
| `language` | `en`, `es`, … (Bark tiene presets `v2/es_speaker_0..9`) |
| `segment_words` | Palabras por segmento (350 ≈ 2,5 min) |
| `total_minutes` | Minutos de habla a generar; `null` = sin fin |
| `drift` | `start`, `end` (0–1) y `over_minutes`: cómo crece la incoherencia |
| `pauses` | Silencios entre frases, párrafos y segmentos (ms) |
| `nonverbal` | Permite `[sighs]`, `[laughs]`, `[gasps]`, `[breath]`, `[clears throat]` en el guion |
| `emotions` | Paleta de emociones permitidas (hay una por defecto) |
| `llm` | `provider` (`ollama`, `openai_compat`, `fake`), `model`, `base_url`, `temperature`, `api_key_env` |
| `tts` | `backend` (`bark`, `chatterbox`, `orpheus`, `kokoro`, `dummy`) y `options` |
| `episode` | Opcional, para episodios largos: `premise`, `audio_minutes`, `arc` (etapas de cada audio), `registers` (registros en rotación) y `acts` → `audios` (`title`, `premise`, `elements`, `ending`) y `cues` (palabras clave → `cues.csv` con los momentos para diseño sonoro). Cada audio es un arco completo; la salida es un WAV por audio en `audios/` |
| `drift.instructions` | Opcional: redacción propia de los 4 niveles de deriva (p. ej. cansancio en vez de locura) |
| `audio` | `sample_rate`, `bit_depth`, `target_lufs`, `peak_dbfs` |

`total_minutes` cuenta palabras habladas; el audio final dura algo más por las pausas.

## Motores de voz

| Motor | Licencia | Emoción | Notas |
|---|---|---|---|
| **Bark** | MIT | Muy expresivo pero impredecible | ~13 s por generación (se trocea en 2–3 frases); presets fijos, sin clonación. Opciones: `models` (`mixed` por defecto / `full` / `small`), `text_temp`, `coarse_temp`, `fine_temp`, `emotion_temp`, `max_duration`, `continuity` (`preset`/`chain`), `emotion_cues`, `offload_cpu` |
| **Chatterbox** | MIT | Control explícito de exageración | Clona una voz desde 5–15 s de audio (`character.voice_ref`). Idea: clonar una voz de Bark para tener voz estable. Tiene modelo multilingüe (español) para más adelante. Añade una marca de agua inaudible (Perth) |
| **Orpheus** | Código Apache; modelo derivado de Llama 3.2 (revisar licencia) | Etiquetas `<sigh>`, `<laugh>`… | Experimental: usa vLLM y en T4 necesita `dtype=half` |
| **Kokoro** | Apache | Baja | Rápido en CPU: solo vista previa local |
| **dummy** | — | — | Tono con la duración estimada; para probar tiempos y la importación en Ableton |

Cada motor va en su propio extra (`.[bark]`, `.[chatterbox]`, …) porque fijan versiones distintas de torch: instala
uno por entorno (los notebooks crean un entorno virtual por motor).

Para añadir otro motor: subclase de `TTSBackend` en `src/monologos/tts/` (implementa `load` y `synthesize`) y
regístrala en `BACKENDS` (`src/monologos/tts/__init__.py`).

## LLM

Por defecto Ollama con `qwen2.5:7b-instruct` (licencia Apache, apta para uso comercial). Cualquier endpoint compatible
con OpenAI también sirve (`provider: openai_compat`, `base_url: https://.../v1`, `api_key_env: NOMBRE_DE_VARIABLE`).

## Desarrollo

```bash
pip install -e ".[dev]"
pytest
```

Los tests usan el LLM falso y el motor `dummy`: no necesitan GPU, red ni modelos.
