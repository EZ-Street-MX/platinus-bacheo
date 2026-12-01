# Anchos de calzada con video propio

Prueba de concepto para tramos rectos y aproximadamente planos. Genera puntos
de control experimentales `fuente=video` sobre el eje OSM. Verifica los dos
bordes en el video antes de usar cada control. El detector Canny/Hough toma
líneas longitudinales extremas como candidatos a guarnición o borde, y reporta
las líneas interiores como candidatas a marcas de carril. Una sombra, otra
calzada o una fila de vehículos puede confundirse con un borde.

## Captura y calibración

1. Fija el celular o la dashcam con un soporte rígido orientado hacia delante,
   paralelo a la trayectoria y nivelado lateralmente. Mide la altura del
   centro del lente y el ángulo hacia abajo respecto al plano local. Mantén
   lente, resolución y encuadre al calibrar y grabar. Desactiva zoom dinámico
   y estabilización que cambie el recorte.
2. Calibra los intrínsecos con un tablero de ajedrez plano y varias fotos con
   posiciones y ángulos distintos. Pasa las imágenes BGR, el número de
   esquinas interiores por columna y fila, altura en metros y cabeceo en
   grados a `video_ancho.calibrar`. Registra el RMS en píxeles y guarda
   `matriz`, `distorsion`, `altura_m` y `cabeceo_deg` en JSON. Convierte los
   arreglos a listas con `.tolist()`.
3. Conduce a velocidad legal y constante, en un carril desde el que se vean
   ambos bordes. Empieza con un tramo recto, sin cruce y con buena visibilidad.
   Registra la traza GPX con hora UTC y sincroniza el primer fotograma con esa
   traza. Coloca el receptor GNSS cerca de la cámara. El comando supone video
   de frecuencia constante. Convierte las trazas NMEA a GPX con sus marcas de
   tiempo antes de procesar.
4. Revisa la calzada asignada y descarta estaciones donde haya giros, bordes
   tapados, cambio de rasante o dos calzadas próximas. El prototipo presupone
   que el eje OSM queda entre los bordes de la sección observada.

```sh
pip install -e '.[video]'
python -m platinus.video_ancho 'Periférico Sur' tramo.mp4 tramo.gpx camara.json \
  2026-12-01T18:00:00Z controles.geojson --cada-s 2
```

## Prueba reproducible

`python -m pytest -qs tests/test_video_ancho.py tests/test_hibrido.py`

Se renderizó un tramo recto plano de 7 m, con borde contrastado y una marca
continua, a 1280×720 y 1.6 m de altura. Se recuperó el ancho con una diferencia
de 0.000 m a tres decimales para cada una de las nueve combinaciones de distancia
(7, 12 y 18 m) y cabeceo (3°, 10° y 17°). Escena y reconstrucción compartieron
los valores exactos de calibración. La prueba GPX comprobó la ubicación sobre el
eje y la conservación de anchos de 3 m y 4 m a cada lado.

Estos resultados corresponden a una escena ideal. Para evaluar exactitud,
compara con anchos medidos en campo o trazados de forma independiente, y
registra también qué porcentaje de los fotogramas produjo controles utilizables.
En el Periférico Sur, los puntos extraídos de la propia ortofoto sirven para
evaluar concordancia con la imagen.
