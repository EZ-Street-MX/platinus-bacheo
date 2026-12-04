---
name: medir-google-earth
description: Protocolo para que Claude mida con computer use, usando la regla nativa de Google Earth Pro, los anchos de la muestra de validación GE01–GE30 (docs/evaluacion/ge_captura.csv). Usar solo para esa muestra; nunca como fuente del motor ni a escala.
---

# Medición de validación en Google Earth Pro con computer use

Excepción a AGENTS.md regla 5, autorizada por el usuario el 2026-12-04, **solo** para la muestra de validación
`docs/evaluacion/ge_puntos.kml` (30 puntos). Sirve de referencia para medir el sesgo del motor; nunca se usa como medición.

## Límites (no negociables)
- Solo los 30 puntos del KML, una pasada. Una vista por punto y una remedición como máximo.
- Solo la **regla nativa** (Ruler → Line, en metros). No se guardan capturas, no se exportan imágenes, no se trazan
  polígonos y nada pasa al motor ni a `data/`.
- **No abrir** `ge_puntos.csv` (contiene `ancho_v8_m`) antes de terminar la captura: la medición debe ser ciega.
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

## Captura
Llenar `docs/evaluacion/ge_captura.csv` sin cambiar columnas, orden ni filas. Después, validar y comparar con
`python scripts/evaluar_ge.py` (estructura y, ya completa, error por partición AJUSTE/PRUEBA).
