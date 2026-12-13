# Traspaso: radios del piloto (Misión Umbral)

Resumen para continuar el proyecto en la sesión **"Plugin de diálogos infinitos con contexto"**. La ficha completa del
personaje está en [`personaje.md`](personaje.md).

## Qué se quiere

- Radios cortas de un piloto espacial, generadas sin fin. La historia se estira tanto como se pueda: el oyente la arma
  de a poco, a medida que el piloto acumula transmisiones. No hay duración objetivo; los episodios se agrupan después.
- **Clips de 10 a 40 segundos, y nunca más de 40.**
- Generación con aleatoriedad. Cada tanda se improvisa sobre la memoria de la historia (canon, estado del arco, hilos
  abiertos), siguiendo el arco del personaje. Las cuatro fases se alternan.
- Uso final: las voces van de fondo, como radio lejana, sobre música ambiental (referencia: *Mount Shrine –
  Subtotem*). La música la produce el autor aparte; **no se incluye** en la generación de voces. Más adelante habrá un
  live de YouTube.

## Personajes y voces que hacen falta

| Personaje | Notas |
|---|---|
| Piloto (principal) | 41 años, calmado, frases cortas, técnico, con fisuras emocionales |
| Directora de operaciones (Tierra) | Firme, procedimental, administra lo que él puede saber |
| Capitán de la estación espacial | Asistencia técnica y humana por radio |
| Hija pequeña | Mensajes muy cortos que lo devuelven a su eje |

Máximo tres interlocutores, sin esposa. Mundo abstracto: no se nombran países ni lugares reales, para que el acento no
quede atado a un origen.

## Lo que se probó y por qué se descartó

- **Mirli (soundbox) + Kokoro 82M**, en Kaggle y en la nube de Claude: funciona y es rápido. En CPU tarda unos 5 s por
  línea de 3 s, y una escena de 16 s completa en 28 s.
- **Descartado por el autor:** las voces suenan neutrales, sin emoción. Además Kokoro solo tiene dos voces en español
  (`em_alex`, `ef_dora`), así que el capitán y la hija salían de cambiar el tono, y la hija no es creíble.
- **Requisito para el reemplazo:** voces con emoción, cuatro timbres distintos en español y una voz infantil creíble.

## Lo que sí sirvió: el tratamiento de radio (ffmpeg)

Por personaje: ruido blanco sumado antes de filtrar, doble paso alto y doble paso bajo, y compresión.

| Personaje | Paso alto | Paso bajo | Estática | Extra |
|---|---|---|---|---|
| Piloto | 320 Hz | 3000 Hz | 0,012 | `acompressor=threshold=0.08:ratio=6`, volumen 1,6 |
| Directora | 450 Hz | 2600 Hz | 0,028 | `acompressor=threshold=0.08:ratio=8`, volumen 1,8 |
| Capitán | 260 Hz | 3400 Hz | 0,018 | `acompressor=threshold=0.1:ratio=5`, volumen 1,5 |
| Hija (mensaje grabado por el parlante) | 500 Hz | 4200 Hz | 0,006 | `aecho=0.8:0.5:18\|37:0.25\|0.15` |

Montaje: un pitido senoidal (≈1,25 kHz, 0,11 s) al inicio de cada transmisión y un corte de estática (0,12 s) al final.

## Infraestructura

- **Kaggle:** cuenta `b1lerfile`, token guardado como secreto de red del entorno Default para `www.kaggle.com`.
  Ojo: las colas de Kaggle (CPU y GPU) a veces no arrancan durante minutos.
- **Repositorio:** esta carpeta `guion/`, en la rama `claude/stoic-thompson-rh8ffb` de `meetnlead/new_data`.
