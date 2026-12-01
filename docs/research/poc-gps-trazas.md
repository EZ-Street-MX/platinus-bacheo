# Ancho circulable a partir de trazas GPS públicas

## Resultado del #113

Consulta del 1 de diciembre de 2026. Se usó la caja del tramo OpenAerialMap
de Periférico Sur y 27 cajas de 0.02° para cubrir el bulevar Solidaridad
completo según el índice local. Se consultaron las páginas hasta obtener una
vacía, con User-Agent identificable, pausa entre solicitudes y caché local.
[API OSM](https://wiki.openstreetmap.org/wiki/API_v0.6#GPS_traces) · [Política de uso](https://operations.osmfoundation.org/policies/api/) · [Atribución](https://www.openstreetmap.org/copyright)

| Tramo | Puntos de toda la zona | Con vector de rumbo admisible | Asociados al corredor | Ventanas con algún punto | Máximo en 100 m y una calzada | Ventanas con ≥200 |
|---|---:|---:|---:|---:|---:|---:|
| Periférico Sur, caja OAM | 72 | 60 | 57 | 11 | 10 | 0 |
| Solidaridad, corredor completo | 19,466 | 4,104 | 159 | 62 | 14 | 0 |

Se asociaron posiciones a una calzada a hasta 20 m del eje y con rumbo a
hasta 30° del sentido. El rumbo se calculó dentro de cada segmento GPX
con pares separados entre 5 y 100 m. Si las dos mejores calzadas quedaron
a menos de 2 m de diferencia, se descartó la posición. Los puntos de una
misma traza están correlacionados y no equivalen a viajes independientes.

El máximo llegó al **5 % del umbral en Periférico Sur** y al **7 % en
Solidaridad**. En Solidaridad, las ventanas con datos se cruzaron con
tramos etiquetados `lanes=4` (33 ventanas), `5` (23) y `2` (6).
Ninguna reunió la densidad requerida para estimar modos y contrastar un
número de carriles. `lanes` es una etiqueta de OSM y carece de valor como
referencia independiente de ancho.

El ensayo no pudo evaluar el MAE ≤ 2 m contra los bordes de imagen en
Periférico Sur porque no hubo ventanas elegibles. Tampoco se estimó el
ruido GPS a partir de estas muestras escasas. El ancho de la banda
P02–P98 describe la dispersión de posiciones, que depende de los
recorridos y del error de localización. La dispersión no se publica como
ancho de calzada ni se usa para calcular m². Un contraste futuro con la
ortofoto mediría concordancia con la imagen. La exactitud requiere
referencia de campo o trazado humano independiente.
[Evaluación del Periférico Sur](../evaluacion/hibrido.md)

## Reproducir

Desde la raíz del repositorio, con las dependencias de PLATINUS instaladas:

```bash
python -m scripts.poc.gps_trazas periferico
PLATINUS_INDICE_OSM=data/indice_hermosillo.sqlite python -m scripts.poc.gps_trazas solidaridad
pytest -q tests/test_gps_trazas.py tests/test_hibrido.py
```

Los JSON guardados en `data/poc/gps/` incluyen el histograma lateral
en intervalos de 2 m, P02–P98 y etiquetas `lanes` por ventana. Los GPX
permanecen en caché local. La consulta es exploratoria y queda fuera del
flujo de medición ordinario.
