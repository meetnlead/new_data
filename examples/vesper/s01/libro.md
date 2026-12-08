# Libro de continuidad — Sesión 01

Lo leo antes de escribir cada crónica. Lo que ya se dijo **no se vuelve a contar**: solo se puede recordar en
media frase si la nueva crónica lo necesita.

## Reglas fijas (biblia)
- Dorita: ninguna palabra de parentesco, ninguna edad ni descripción, ningún lugar. Nadie más la nombra.
- Números en letras, sin siglas, sin exclamaciones. Frases cortas: Bark lee mejor de a dos oraciones.
- Vesper nunca aterriza. Meridian responde con amabilidad y nunca responde de verdad.
- Rastros de Dorita (usar con moderación, nunca en dos crónicas seguidas): la estrella de papel en el panel y
  la pregunta "¿la Luna es fría?".

## Voz de Daniel (feedback del usuario)
- Referencia de tono: el astronauta contemplativo de *Ad Astra*. Calmo, plano, simple, técnico; informa antes de sentir.
  Se mide a sí mismo (pulso, respiración) y registra ("Logged.", "Nominal.").
- Las muletillas ("uh", "um") están permitidas y son bienvenidas: es un piloto que piensa en voz alta. Una por clip
  como máximo, en medio de la frase y antes de un dato o de una decisión. El control de calidad no las cuenta como error.
- Humor seco y escaso. Nada de frases poéticas largas: una imagen concreta y corta por clip.

## Guía de realismo (desde el clip 032: un clip de 12–14 s a la vez)
- **Duración:** de 26 a 34 palabras y menos de 220 caracteres, en una sola toma de Bark.
- **Curva tonal con medida:**
  - `...` para una pausa corta y `—` para un corte o una autocorrección ("I— I checked.").
  - Una muletilla como máximo, antes de un dato o de una decisión.
  - De vez en cuando, una frase que se apaga o un arranque en falso.
  - MAYÚSCULAS en una palabra.
  - Una etiqueta como máximo: `[sighs]`, `[clears throat]`, `[laughs]` o `[gasps]`.
- **Temperatura base (desde el 032):** 0.85/0.7/0.5 (texto/gruesa/fina). El usuario eligió 0.85 frente a 0.7.
- **Voz ancla:** si el usuario elige una toma como referencia, su `.npz` va en "Ajustes de voz" y el worker se
  reinicia con `--voice`.

## Hechos establecidos (por crónica)
- **Fórmula de apertura que funciona en Bark:** "<tiempo> into the mission." y el nombre al final de una frase
  ("This is the first entry, Dorita."). Evitar "Mission hour …" al inicio y "Dorita..." tras pausa: Bark los traba.
- **1 · 000:40** · Primera entrada, ya en órbita terrestre. La cabina es más chica que la del entrenamiento: un
  asiento, una ventanilla del tamaño de un libro, la escotilla al alcance del brazo. Le promete contarle todo:
  fallas, vistas, horas largas. Pulso sesenta y dos. Meridian: "a tiempo".
- **2 · 002:15** · El reloj de pulsera (mecánico, cristal rayado) se atrasó cuatro minutos por nueve minutos de
  vibración en el ascenso; lo pone en hora contra el reloj del panel. "Le gusta que necesite de él para ser honesto".
  *(Reemplazada por los microclips 2–4: reloj cuatro minutos atrasado, puesto en hora contra el panel, "I trust it more than I should".)*
- **5–7 · 004:50–004:58** · Primera puesta de sol orbital (naranja, azul, negro). Dieciséis por día, las va a contar.
  Cabina al veinte por ciento de luz; ventiladores y bombas, nunca hay silencio, no le molesta.
- **8–9 · 007:30** · La noche antes del lanzamiento caminó solo hasta la plataforma; el vehículo venteaba como si
  respirara. Pulso esa noche: cincuenta y ocho. "I always check."
- **10–12 · 010:05–010:12** · Inyección translunar: cuenta regresiva, seis minutos de presión en el pecho, la Tierra se
  achica. Corte de motor, trayectoria nominal, tres días hasta la Luna.
- **13–14 · 013:40** · Tessera en la bodega sellada detrás del asiento; "relay for the far side", según el manifiesto.
  Nunca la vio: la cargaron después de que lo ataron al asiento.
- **15–16 · 019:20** · P1: el calefactor de Tessera consume cuarenta vatios por encima de lo especificado. Meridian:
  "within margins". "I've heard that one before."
- **17–18 · 026:00** · Primer sueño: brazos flotando como sonámbulo; seis horas previstas, dormirá cuatro.
- **19–20 · 031:10** · La antena de alta ganancia corta cada veinte segundos; la apunta a mano hasta recuperar el enganche.
- **21–22 · 038:45** · Desayuno (huevos rehidratados, café con pajita, agua de las pilas que no sabe a nada); dos horas
  de cintas de ejercicio.
- **23–24 · 044:30** · P2: eco de radar, rumbo dos siete cero, nueve segundos y desaparece. Nada en las cartas. Lo registra.
- **32 · 069:40** · Tapa la Tierra con el pulgar desde la ventanilla; siente que hizo algo malo y baja la mano.

## Hilos abiertos
- La promesa de contarle todo (sostiene la serie; no volver a enunciarla, cumplirla).
- Tessera: calefactor de más (P1). El eco de radar (P2) volverá en el clip de P4.
- La antena de alta ganancia ya falló una vez: morirá del todo en el relevamiento.

## Palabras e imágenes gastadas
Palabras de contenido que ya aparecieron dos o más veces, o imágenes que ya se usaron. Evitarlas en la crónica siguiente.

- Imágenes: ventanilla "del tamaño de un libro"; tocar la escotilla con el brazo estirado.
- Fórmulas: "Pulse is …" (dejar pasar varias crónicas), "I'll talk to you again soon".
- "Logged" (usado en 5 y 24: no repetir antes del clip 35), "within margins" (reservado para Meridian),
  "nominal", "steady", "nothing" (24).
- "small thing(s)", "keep it honest" (la honestidad es un tema: reservar para pistas mayores).

## Ajustes de voz
Temperatura de Bark por crónica (semántica/gruesa/fina) y lo que se corrigió tras escuchar.

**Vigente desde el 032:** voz ancla corta `examples/vesper/voces/daniel_004_corta.npz` · temperaturas 0.85/0.7/0.5 · int8.
(Antes, 001–031: preset `v2/en_speaker_6` a 0.7/0.7/0.5. El 032 se grabó a 0.7 y a 0.85; el usuario eligió 0.85 "definitivamente".)

| # | Toma elegida | Temperaturas | Error de pronunciación | Duración | Nota |
|---|---|---|---|---|---|
| 1 | a (semilla 2131) | 0.7 / 0.7 / 0.5 | 3,7 % | 51,4 s | Rehecha: la primera versión trababa la hora y el nombre en la apertura |
| 32 | b (0.85) | 0.85 / 0.7 / 0.5 | 15,6 % | 12,6 s | Primera con voz ancla corta. La toma a 0.7 (14,7 s) quedó descartada |
