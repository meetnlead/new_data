# Misión Umbral: ficha del personaje

Base sobre la que se improvisan las transmisiones. Versión del autor (`guion/personaje.md`, rama
`claude/stoic-thompson-rh8ffb`), con los cambios del 13 de diciembre: el piloto es **Víctor**, la hija queda fuera por
ahora y los interlocutores son dos **coros de voces** que eligen al azar quién contesta.

## Concepto

> **Idioma (13 dic): inglés.** Bark en español balbuceaba y mezclaba idiomas; en inglés la voz es estable y expresiva.
> Víctor usa `v2/en_speaker_6` a 0.85 (lo aprobado en Vesper). El "excrutor lateral" se dice *lateral thruster*; las
> balizas, *beacons*; la central, *Central*; la estación, *Station*.

**Fragmentos de pocos segundos (3 a 12 s)**: lo que un piloto dice al micrófono mientras trabaja, y queda registrado como
parte de la comunicación. Nunca más de 40 s. La historia no tiene una duración
objetivo: se estira tanto como se pueda. El oyente la arma de a poco, a medida que el piloto acumula transmisiones.
Las voces van de fondo, como una radio lejana sobre música ambiental. La música se produce aparte.

**Mundo abstracto:** no se nombra ningún país, ciudad ni lugar real, para que ningún acento quede atado a un origen.

## El piloto

| | |
|---|---|
| **Nombre e indicativo** | Víctor |
| **Edad** | 41 años |
| **Origen** | Serrano, criado en las afueras de las grandes urbes, lejos de las ciudades de colores y del olor a sulfato de las máquinas, las calles y los puertos de aterrizaje |
| **Oficio** | Piloto de pruebas en naves portacargas; después, piloto de reconocimiento en la época posterior al *reset* |
| **Voz** | Bark `v2/en_speaker_6`, a 0.85 (en español era `es_speaker_2`, descartado) |

**Infancia.** Su padre fue chofer y cuidador nocturno de un observatorio en los cerros. Él pasó noches enteras en la
cabina de la camioneta, mirando cómo se abrían las cúpulas. El padre no sabía nada de astronomía, pero le repetía una
frase que él lleva consigo: *"Allá arriba nadie te va a apurar."*

**Cómo habla.** Calmado, preciso, de frases cortas. Usa el lenguaje técnico con naturalidad y, de pronto, se le escapa
algo íntimo que corta enseguida con un dato o una broma seca. Cuando está nervioso cuenta cosas: segundos, tornillos,
vueltas a la Luna. Le habla a la nave como si fuera una compañera.

**Certezas.** El satélite que lleva tiene un viaje mucho más largo por delante. Su trabajo es solo orbitar la Luna,
ajustar coordenadas y expulsar el satélite en el momento justo, para que empiece su viaje y él pueda volver a la Tierra.

**Dudas y conflicto.**
- En la primera vuelta completa a la Luna, el **excrutor lateral** (despresuriza válvulas y mantiene la nave en el eje)
  no se activó a tiempo. Eso retrasa la misión, la expulsión del satélite y la vuelta a casa.
- Para repararlo junto con la central, el piloto revisa **bitácoras digitales**: la documentación de la nave, la del
  artefacto que lleva y la de la misión del satélite.
- La **segunda vuelta**, que no estaba planeada, deja a la vista **balizas** que en la primera no se veían. Son parte
  de la misión. La central se niega a darle más información y le pide que se limite a sus tareas.

## Los dos coros (en lugar de personajes fijos)

Nunca contesta la misma persona: cada aparición sortea una voz distinta del coro y otra cadencia. La inestabilidad de
Bark se vuelve un recurso: la central es una institución con muchas caras; la estación, un grupo de colegas.

| Coro | Cuándo entra | Qué aporta | Voces (Bark) |
|---|---|---|---|
| **La central de control** (Tierra) | Solo cuando hay **conflicto**: una falla, una orden, información negada, un retraso | Procedimiento, firmeza, lo que no se le dice. Algunas voces son más frías y otras más empáticas | `es_speaker_9`, `es_speaker_8`, `es_speaker_0`, `es_speaker_1`, `es_speaker_5` |
| **La estación espacial** | Solo cuando Víctor **necesita a un par**: dudas, soledad, ayuda técnica, algo bueno que compartir | Asistencia técnica y humana, complicidad, datos a su favor | `es_speaker_4`, `es_speaker_3`, `es_speaker_6`, `es_speaker_7` |

La mayoría de las transmisiones son de **Víctor solo** (entre el 65 y el 75 %). Quién entra lo decide
`tools/umbral/director.py` (ver `historias/umbral/README.md`).

**Los silencios.** A veces la Tierra contesta y a veces nadie responde. En la cara oculta de la Luna la radio queda
bloqueada, y él habla igual. Esas son las transmisiones más íntimas.

## Cómo suena (realismo, no guion)

- **Nada de rituales en cada audio.** Sin "Víctor, cambio" ni "Víctor, fuera" de cierre: solo cuando la situación lo
  pide (llama a la central, se despide antes de la cara oculta).
- Habla **mientras hace algo**: lee un dato, ajusta una válvula, se interrumpe, retoma.
- **Marcas de realismo** (con medida, como en Vesper): "uh", "um", "okay" antes de un dato o una decisión; `...`
  para una pausa; `—` para un corte o una autocorrección; una palabra en MAYÚSCULAS; a veces una etiqueta:
  `[sighs]`, `[laughs]`, `[clears throat]`.
- Palabras cortas y comunes; números en letras (*three*, no 3).

## Fases (se alternan, no siguen el orden de los hechos)

1. **Órbita lunar:** su día a día, operaciones, motivaciones, pensamientos, certezas y dudas. Aquí aparecen la falla
   del excrutor, las bitácoras y las balizas.
2. **La Tierra, antes de partir:** prácticas de vuelo y en la torre, nervios, el anhelo, la sorpresa y la convicción.
   Prácticas por radio y diario de voz.
3. **El satélite:** preparación, puesta a punto y despliegue.
4. **El regreso a casa.**

## Fuera por ahora

- **La hija:** Bark no tiene una voz infantil creíble en español. Vuelve cuando haya un motor que la resuelva.
