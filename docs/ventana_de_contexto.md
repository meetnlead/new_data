# Fase "ventana de contexto" — Episodio 1: *Dear Dorita: The Vesper Logs*

La "ventana de contexto" es todo lo que el modelo de lenguaje necesita saber para escribir 24 horas de monólogo sin
perder el rumbo: quién habla, a quién, dónde, qué presión lo empuja, qué relato se cuenta y cómo termina cada audio.

- Archivo de producción, que el generador lee: [`examples/vesper/vesper.yaml`](../examples/vesper/vesper.yaml). Está en
  inglés, porque el monólogo se escribe y se locuta en inglés.
- Este documento es la biblia en español: explica las decisiones para revisarlas y editarlas.

## 1. Estructura del episodio

| Nivel | Cantidad | Duración | Qué garantiza |
|---|---|---|---|
| Episodio | 1 | 24 h | Una pregunta dramática que se responde al final |
| Actos | 6 | ~4 h | Cada uno cambia la situación del piloto |
| Audios | 48 (8 por acto) | 30 min | Un arco completo: se puede escuchar solo |
| Segmentos | 12 por audio | ~2,5 min | Lo que el modelo escribe en cada llamada |

**El arco de cada audio** se reparte entre sus 12 segmentos:
1. **Marco:** entra a mitad del momento, con un detalle que sitúa dónde y cuándo estamos (hora de misión, posición).
2. **Contexto:** la tarea y lo que está en juego.
3. **Desarrollo:** la operación avanza y un detalle llama su atención.
4. **Complicación:** algo falla o no cuadra.
5. **Clímax:** el piloto lo enfrenta.
6. **Desenlace:** lo que hizo y lo que le costó.
7. **Final:** una imagen que cierra el audio y deja un solo hilo abierto, que retoma el audio siguiente.

El audio no "empieza" con saludo ni resumen, pero sí termina. El generador le da al modelo, desde el primer segmento,
el final previsto del audio, para que lo prepare. En el primer segmento de cada audio le recuerda además cómo terminó
el anterior, para que la continuidad se note sin repetirlo.

**Los registros alternan en rotación**, uno dominante por segmento, para cubrir lo que pediste:
operaciones → sentimientos → observación (física y química lunar) → avería y solución → rutina (cuerpo, comida,
sueño, horas para volver) → el propósito de la misión → aventura → anomalías (luces, sonidos, radar).

## 2. Referencias y cómo se usan

| Referencia | Qué tomamos |
|---|---|
| Robert Browning, el monólogo dramático (*My Last Duchess*) | Hay un oyente implícito, y el hablante revela más de lo que quiere |
| Samuel Beckett, *La última cinta de Krapp* | Un hombre solo, una grabadora, la memoria como materia del relato |
| Jean Cocteau, *La voz humana* | Hablarle a alguien que no puede responder sostiene la tensión durante horas |
| Alan Bennett, *Talking Heads* | El oyente entiende cosas que el narrador no ve |
| Stanislavski / Robert McKee | Lo que quiere (cumplir la misión) frente a lo que necesita (la verdad, y contársela a Dorita) |
| Lajos Egri | Personaje tridimensional (físico, social, psicológico) y una premisa que la obra demuestra |
| *Las mil y una noches* | Contar para seguir vivo: el motor de un relato largo |
| Tono pedido: voz en off contemplativa de ciencia ficción, neo-noir, futuros opacos | Voz baja, regulada, analítica, melancólica. Instituciones que ocultan cosas. Dudas sobre qué es real |

Las películas y series se usan solo como referencia de tono. El personaje, la nave, la misión y la trama son originales.

## 3. Personaje

**Daniel Arce**, 43 años, piloto de pruebas convertido en astronauta, único tripulante de la cápsula *Vesper*.
- **Físico:** entrenado para mantener el pulso bajo y los informes limpios. Dice en voz alta sus pulsaciones.
- **Social:** su vida entera es el programa espacial. Su vínculo con el mundo es Dorita.
- **Psicológico:** leal al programa por formación y desconfiado por instinto. Cree que no le contaron el verdadero
  objetivo de la misión. Pasó la vida obedeciendo procedimientos y teme estar a punto de obedecer uno que esconde la verdad.
- **Quiere:** cumplir la misión perfecta. **Necesita:** decidir qué verdad le cuenta a Dorita.
- **Premisa:** *un hombre que obedece sin saber por qué solo sigue siendo humano si le dice la verdad a quien ama.*

**Dorita.** Daniel le habla a ella durante las 24 horas, con amabilidad, paciencia y dedicación: es la persona más
importante de su vida. **No sabemos quién es.** El generador tiene prohibido decirlo:
- Ninguna palabra de parentesco ni de relación (hija, esposa, hermana, madre, amiga, pareja).
- Ni su edad, ni una descripción de ella, ni pistas de dónde está.
- Nadie más la nombra: Meridian nunca la menciona y nunca llega un mensaje suyo.

Solo hay rastros: una estrella de papel plegada que ella le dio, pegada al panel, y la última pregunta que le hizo,
si la Luna es fría. El oyente arma a Dorita con lo que Daniel le dice, y esa pregunta (¿quién es?) sostiene el
relato tanto como el misterio de la misión.

**Voz:** presente, frases cortas, silencios marcados por los puntos. Usa vocabulario técnico y luego se lo explica a
Dorita con claridad. La llama siempre por su nombre, con suavidad. Nunca grita ni usa exclamaciones; como mucho, un
poco de humor seco por audio. A veces imagina sus preguntas y las responde.

## 4. Mundo y misión (2026)

- **Vesper:** cápsula de un solo asiento con una ventanilla. Por dentro: ventiladores, bombas, relés, el registro de
  radio y el dibujo de Dorita pegado al panel.
- **Tessera:** el satélite a bordo. Oficialmente es un repetidor de comunicaciones para la cara oculta, con destino a
  la órbita publicada. Sus propulsores son pequeños: sirven para ajustar su órbita, no para bajar de 100 km por sí
  misma.
- **Meridian:** el control de misión. Responde siempre con amabilidad y siempre de forma procedimental: nunca responde
  de verdad.
- **Cronología (9 días):** órbita terrestre → impulso hacia la Luna → 3 días de travesía → inserción en órbita lunar
  detrás de la Luna → relevamiento del suelo → **una última vuelta completa** → **descenso orbital** → eyección de
  Tessera detrás de la Luna, sin contacto con la Tierra → ascenso a 100 km → regreso → reentrada y amerizaje.
- **Vesper nunca aterriza.** Aterrizar para soltar un satélite no tiene sentido técnico: un satélite se suelta desde
  órbita, y volver a despegar exigiría otro cohete. Lo que sí hace Vesper es bajar su órbita. Como Tessera no puede
  bajar sola a su órbita baja sobre Daedalus, Vesper la lleva: baja el punto más bajo de su órbita a ~15 km, pasando
  sobre bordes de cráter que se alzan varios kilómetros, la suelta y vuelve a subir.
- **Por qué hace falta un piloto.** La maniobra ocurre detrás de la Luna, sin contacto con la Tierra, justo donde el
  radar muestra ecos fantasma y el reloj deriva. Ningún automatismo es fiable ahí. Daniel lo deduce en el audio 34.
- **Ciencia real:** ~384.000 km y ~1,3 s de retardo de radio. Órbita baja a ~100 km, con una vuelta de poco menos de
  2 h y ~45 min sin señal en cada vuelta. La superficie va de +120 °C al sol a −170 °C de noche. Hay mesetas de
  anortosita y mares de basalto, hielo en cráteres que nunca reciben sol en el polo sur, y concentraciones de masa que
  deforman las órbitas bajas. Destacan la cuenca Polo Sur–Aitken y el cráter Daedalus, el lugar más silencioso en
  radio cerca de la Tierra, donde los astrónomos sueñan con instalar radiotelescopios.

## 5. El misterio: escalera de pistas

Las pistas suben en este orden. **La verdad nunca se dice**, no aparecen extraterrestres y Meridian nunca confirma nada.

1. El calefactor de Tessera consume más energía de la documentada (audio 4).
2. Un eco de radar de nueve segundos donde no debería haber nada (8).
3. Pasos de la lista de despliegue marcados "solo para el equipo de carga" (11).
4. El eco fantasma acompaña a la nave cuatro minutos a distancia constante (13).
5. Tessera hace una autoprueba por su cuenta, con un enlace cifrado hacia un destino desconocido; se enciende una luz verde fuera de especificación (16).
6. Un silbido descendente durante cada pérdida de señal, que se repite cada 47 segundos (22).
7. Mapas de gravedad que no coinciden y una respuesta de Meridian que tarda 11 segundos en vez de 1,3 (23–24).
8. Un brillo dentro de un cráter en sombra eterna (25).
9. La bodega de Tessera se enfría por debajo de lo posible: enfría un instrumento, como los que escuchan (27).
10. Un reloj que deriva solo detrás de la Luna (30).
11. Todas las anomalías se agrupan sobre Daedalus (31).
12. El vector de eyección no apunta a la órbita publicada sino a Daedalus (33).
13. El vector exige que Vesper baje a ~15 km, una maniobra que no figura en ningún documento. Ahí entiende por qué la misión necesitaba un piloto (33–34).
14. Durante el descenso, sin señal, el silbido es constante. Tessera se suelta, se acomoda en su órbita y orienta su antena hacia la superficie. Al subir, el silbido se apaga (37–39).
15. La luz de Tessera parpadea cada 47 segundos (40). Una luz acompaña la cápsula en el regreso (44). Un segundo de silbido en el apagón de la reentrada (47).

**Final del episodio (audio 48):** amerizaje. Daniel le cuenta a Dorita lo que vio, lo que cree y lo que no sabe, y le
promete contarle la verdad en persona. La Luna sale sobre el océano y él sabe que nunca volverá a mirarla igual. Es un
final cerrado para el personaje y abierto para el misterio, así que da pie a un episodio 2.

### Función del silbido

Se mantiene, y lo diseñas tú como sonido en Ableton: el monólogo sigue siendo solo voz. Cumple cuatro funciones:
1. **Es la única pista que se oye.** El resto se cuenta; el silbido se escucha. En un medio de audio, el misterio tiene sonido.
2. **Sugiere intención.** Repetirse cada 47 segundos lo separa del ruido y plantea la pregunta central: ¿alguien llama o alguien escucha?
3. **Es un espejo de Daniel.** Él le habla a alguien que no responde (Dorita); al silbido, alguien lo llama y él no responde.
4. **Marca la estructura.** Solo suena sin señal con la Tierra, se vuelve constante en el descenso, se apaga después de
   soltar a Tessera y vuelve un segundo en el apagón de la reentrada.

**Para la mezcla:** al exportar, `cues.csv` lista cada párrafo donde Daniel menciona el silbido, con su archivo
`audio_NN.wav` y sus tiempos de inicio y fin dentro de ese archivo. Ahí colocas el sonido. Las palabras que se buscan
se configuran en `episode.cues` del YAML.

## 6. Actos

| Acto | Hora de misión | Qué pasa |
|---|---|---|
| I. Ascent | 0–28 h | Órbita terrestre, impulso hacia la Luna, rutinas, primeras dudas sobre la carga |
| II. The Crossing | 28–96 h | La travesía: la Luna crece, la Tierra se achica, Tessera actúa con agenda propia |
| III. The Far Side | 96–112 h | Inserción en órbita en silencio de radio, primer amanecer de Tierra, primer silbido |
| IV. Survey | 112–150 h | Relevamiento del suelo, averías acumuladas, las pistas apuntan a Daedalus |
| V. The Orbit | 150–168 h | La última vuelta, el dilema, el descenso a 15 km sobre Daedalus y la eyección detrás de la Luna |
| VI. Return | 168–212 h | Regreso con la nave dañada, el informe, la reentrada y el amerizaje |

El detalle de los 48 audios (título, premisa, elementos y final) está en el YAML, en `episode.acts`.

## 7. Averías y soluciones previstas

Reloj de pulso tras el lanzamiento (1) · tartamudeo de la antena de alta ganancia (2), que falla del todo en el 26 y
obliga a usar la antena de baja velocidad: se acaba el video, solo queda la voz · filtro de dióxido de carbono (6) ·
sensor de estrellas cegado por el sol, con avistamiento manual (8) · burbujas en el agua de las pilas de combustible
(12) · órbita deformada por concentraciones de masa, con corrección (23) · sensores térmicos imposibles (27) · deriva
del reloj (30) · fuga en un grupo de propulsores y nuevo corredor de reentrada (42) · falsa alarma del escudo térmico
(45). Una avería resuelta no vuelve, salvo que el plan lo indique.

## 8. Decisiones vigentes (puedes cambiarlas)

- Nombres: Daniel Arce, la cápsula Vesper, el satélite Tessera, el control Meridian.
- **Dorita sin identidad.** Se elimina la historia con Lena: era un recurso muy repetido.
- **Descenso orbital sin aterrizaje:** la maniobra técnica que da sentido a la presencia del piloto.
- **El silbido de 47 segundos, diseñado en Ableton.** La idea parte de algo real: las tripulaciones de Apollo
  reportaron una "música" en la cara oculta, que se explicó como interferencia de radio.
- Una deriva suave (de 0 a 0,35): cansancio y aislamiento, no locura.
- Duración: 48 audios de 30 min. Si prefieres audios de 20 min, cambia `audio_minutes: 20` y el generador reparte el
  arco en 8 segmentos. Para mantener 24 h, agrega audios o actos.

## 9. Cómo se genera

```bash
monologos script examples/vesper/vesper.yaml --out out/vesper            # escribe el guion, reanudable
monologos render examples/vesper/vesper.yaml --out out/vesper            # convierte a voz
```

La salida para Ableton es `out/vesper/audios/audio_01.wav … audio_48.wav`, cada uno con su `.srt`, más un
`markers.csv` con audio, segmento y etapa del arco, y `cues.csv` con los momentos del silbido.
