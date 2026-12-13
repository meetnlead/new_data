# Misión Umbral — cómo se produce (para cualquier IA)

Radios de **Víctor**, piloto en órbita lunar, de 10 a 40 s. Ficha y mundo: [`personaje.md`](personaje.md). Voces,
probabilidades y radio: [`voces.yaml`](voces.yaml). Antes de escribir, lee también
[`aprendizajes.md`](aprendizajes.md) (si existe) y el final de [`registro.jsonl`](registro.jsonl).

Todos los comandos, desde la raíz del repo con `PY=${MONOLOGOS_PY:-/opt/monologos/venv/bin/python}`.

## Una transmisión por vuelta
1. **Elige el beat** según el arco y los hilos abiertos (`elementos.json`): fase, cara oculta o no, tensión, si hay
   conflicto y si Víctor necesita a un par.
2. **Pregúntale al director** quién contesta:
   ```bash
   $PY tools/umbral/director.py <N> '{"fase": "orbita", "conflicto": "...", "necesita_par": false, "tension": 0.6}'
   ```
   - La central (Tierra) entra solo con **conflicto**; la estación, solo cuando Víctor **necesita a un par**; en la
     cara oculta nadie contesta; un freno mantiene a Víctor solo en la mayoría de los clips.
   - Escribe **según la decisión**: si dice `null`, Víctor está solo; si elige un coro, su réplica va como **otro
     fragmento corto, aparte**, después del de Víctor.
3. **Escribe** una línea en `clips.jsonl` con la decisión copiada en `director` y los **elementos narrativos** que
   introduce o mueve (`tipo`: conflicto, obstáculo, aliado, antagonista, certeza, duda, pista o recuerdo; `estado`:
   abierto, tensando o resuelto; `con`: central, estacion o null).
   - **Un fragmento = una línea de 3 a 12 s** (de 6 a 25 palabras), una sola toma: se graba en 25–50 s.
   - **En inglés** (desde el 13 dic). Natural, no guion: sin "Víctor, cambio/fuera" en cada audio; muletillas, pausas y cortes (ver `personaje.md` y
     `aprendizajes.md`). Números en letras. Mundo abstracto: sin países ni lugares reales.
   - Uno por uno: el siguiente se escribe improvisando sobre lo que acaba de sonar.
4. **Graba**: `$PY tools/umbral/escena.py <N>` → `out/umbral/<nnn>_<fase>.wav` (radio) y las tomas secas.
5. **Muestra** el WAV al usuario con su ficha (quién habla, voz, decisión del director y por qué, WER) y **espera su
   visto bueno**.
6. **Al aprobar**, registra: `$PY tools/umbral/registro.py <N> [--rehechos K] [--nota "..."]`. Eso alimenta
   `registro.jsonl`, `estado.json` (historial de quién contestó, última voz de cada coro) y `elementos.json`.

## Siempre que se pause o se detenga la grabación: retrospectiva
1. `$PY tools/umbral/retrospectiva.py` escribe `retrospectivas/<fecha>.md` con la foto completa: curva de tensión,
   hilos abiertos y estancados, quién habló y con qué voz, qué se aprobó a la primera y qué se rehízo, marcas, WER por
   voz y palabras gastadas.
2. **Lee la foto entera** y completa su sección "Lectura": qué funcionó, qué se agotó, qué tensión falta, qué
   antagonismo crece o se diluye, qué voces y cadencias conviene favorecer o descartar.
3. Agrega lo aprendido a `aprendizajes.md` (nunca borres lo anterior).
4. Los ajustes al director (`voces.yaml`) o al arco se dejan como **propuestas**: se aplican cuando el usuario las
   apruebe al retomar.
