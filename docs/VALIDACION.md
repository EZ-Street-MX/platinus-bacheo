# Validación de mediciones

Sin mediciones de referencia **no se reporta precisión**. Este archivo registra comparaciones reales.

## Protocolo 1 — Ancho de calzada en Solidaridad (Google Earth, regla)
En cada punto medir el **ancho de asfalto de la calzada sentido sur→norte (A→B)**, de guarnición a guarnición
(sin camellón ni banqueta), perpendicular al eje. Anotar fecha de la imagen de Google Earth.

| km | Punto (lat, lon) | Carriles OSM | Ancho modelo (m) | Ancho medido (m) | Fecha imagen |
|---|---|---|---|---|---|
| 0.0 | 29.037776, -110.958533 | 2 | 6.2 |  |  |
| 2.2 | 29.057271, -110.965306 | 4 | 12.4 |  |  |
| 4.3 | 29.073733, -110.976552 | 4 | 12.4 |  |  |
| 6.2 | 29.089297, -110.989659 | 4 | 12.4 |  |  |
| 8.5 | 29.109598, -110.992321 | 5 | 15.5 |  |  |
| 10.7 | 29.130812, -110.992629 | 5 | 15.5 |  |  |
| 13.0 | 29.149592, -110.996524 | 5 | 15.5 |  |  |
| 15.1 | 29.170393, -110.998551 | 5 | 15.5 |  |  |

Herramienta: `python3 -m platinus.validacion anchos docs/VALIDACION.md` y `python3 -m platinus.validacion areas medido.geojson referencia.geojson` (IoU, error de área, intervalo bootstrap con n ≥ 5).
Uso: con ≥ 8 mediciones se calibra el ancho de carril efectivo (`config.py`) y se calcula el error del modelo por punto.
Opcional de alto valor: área medida a mano de 1–2 tramos completos de ~500 m (polígono en Google Earth) para comparar m².

## Resultados
(pendiente)
