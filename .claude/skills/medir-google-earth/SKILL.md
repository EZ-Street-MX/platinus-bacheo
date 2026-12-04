---
name: medir-google-earth
description: Protocolo para que Claude mida con computer use, con la regla nativa de Google Earth Pro, las muestras de validación GE01–GE30 (anchos, ge_captura.csv) y GT (áreas de tramos, ge_tramos_captura.csv). Usar solo para esas muestras; nunca como fuente del motor ni a escala.
---

# Medición de validación en Google Earth Pro con computer use

Excepción a AGENTS.md regla 5, autorizada por el usuario el 2026-12-04, **solo** para las muestras de validación
`docs/evaluacion/ge_puntos.kml` (30 puntos, anchos) y `docs/evaluacion/ge_tramos.kml` (un tramo de 250 m por vía, áreas). Sirve de referencia para medir el sesgo del motor; nunca se usa como medición.

## Límites (no negociables)
- Solo los puntos y tramos de los dos KML, una pasada. Una vista por punto y una remedición como máximo.
- Solo la **regla nativa** (Ruler → Line, en metros). No se guardan capturas, no se exportan imágenes, no se trazan
  polígonos y nada pasa al motor ni a `data/`.
- **No abrir** `ge_puntos.csv` ni `ge_tramos.csv` (contienen los valores v8) antes de terminar la captura: la medición debe ser ciega.
- Atribución en cualquier documento: «Imagen © Google / proveedor indicado en la vista, fecha según Google Earth Pro».

## Qué se mide
- **Una sola calzada: la que contiene el marcador**, de borde a borde del asfalto (guarnición a guarnición),
  perpendicular al eje de la vía. El mismo criterio que `ancho_v8_m` (`scripts/puntos_google_earth.py:ancho`).
- Se incluyen los carriles de circulación y los carriles de estacionamiento asfaltados que están dentro de la calzada.
- Se excluyen camellones, isletas, banquetas, guarniciones, cunetas o losas de concreto hidráulico, terracería y
  accesos a predios.
- Calle sin camellón: la calzada completa.

## Procedimiento por punto
1. Doble clic en `GEnn` (Places → PLATINUS puntos de ancho) y cerrar el globo de información.
2. Ubicar la sección **en el marcador**. Si la etiqueta tapa los bordes, desactivar las etiquetas o desplazarse como máximo
   ±10 m a lo largo de la misma calzada, sin cruzar una bocacalle ni un cambio de ancho, y anotar el desplazamiento.
3. Regla: clic en un borde y luego en el borde opuesto. Verificar con zoom de pantalla que los dos extremos queden sobre
   el borde. El rumbo de la regla debe quedar a 90° ± 5° del eje: si no, repetir.
4. Leer `Map Length`, con 2 decimales, y la fecha de la imagen en la barra inferior (`Imagery Date`, en formato `AAAA-MM-DD`).
5. Marcar `dudoso_si_no = si` si algún borde está tapado (árbol, sombra, vehículo) en más de 0.5 m, si es ambiguo
   (transición a concreto o terracería) o si hubo que desplazarse. En la nota se describe la causa.
6. Si un punto no se puede medir de forma confiable (borde invisible, obra, imagen borrosa), dejar `ancho_medido_m`
   vacío y explicar el motivo en `nota`. **Nunca estimar.**

## Áreas por tramo (GTnn)
1. Doble clic en `GTnn` (carpeta PLATINUS tramos de área): la línea amarilla es el eje OSM y las rojas son los cortes de inicio y fin.
2. Regla → **Polygon**, en metros cuadrados. Trazar el asfalto de **todas las calzadas** entre los dos cortes, siguiendo
   las guarniciones. Cada calzada es un polígono aparte: el camellón no se cruza. La regla mide un polígono a la vez, así
   que se anota cada `Area` y se suman en la nota (`calzada N 1,234.5 + calzada S 1,180.2`).
3. Se incluye la parte de las bocacalles que cae dentro del corredor, hasta la prolongación de la guarnición de la vía.
   Se excluyen camellones, isletas, banquetas, concreto hidráulico y accesos a predios.
4. Vértices cada ≤ 20 m en recta y más densos en curvas. Si el tramo no cabe en una vista, se traza en varias partes
   (desplazando la vista sin cerrar el polígono) y se anota.
5. Dudoso si más del 10 % del borde está tapado o es ambiguo. Vacío con motivo si no se puede trazar de forma confiable.

## Captura
Llenar `ge_captura.csv` (anchos) o `ge_tramos_captura.csv` (áreas) sin cambiar columnas, orden ni filas. Validar y
comparar con `python scripts/evaluar_ge.py` o `python scripts/evaluar_ge.py --tramos` (error por partición, solo con la captura completa).
