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

## Prueba real 1 — Periférico Sur sobre ortofoto OpenAerialMap (2026-12-01)
- Imagen: OAM `5e223b4e50259f000541fc3c` ("akiwik,i", tirogue), **CC BY 4.0**, 2020-01-17, GSD terreno 0.065 m
  (EPSG:3857 0.0746). Huella ≈ 0.6 × 0.5 km; cubre ~600 m del Periférico Sur (27.5 % de la zona de análisis).
- Segmentador clásico 0.1: asfalto 22,201 m², concreto 731 m², desconocido 1,351 m², vegetación 1,284 m², otro 12,284 m²
  (solo dentro de la parte cubierta). Tiempo 171 s CPU. Superposición: `docs/evidencias/oam-periferico-clasico-v1.jpg`.
- **Revisión visual:** la calzada se detecta bien, pero el asfalto se extiende a **estacionamientos y patios contiguos**
  → sobrestimación de la carpeta vial. Sin polígonos de referencia aún: **no hay error cuantificado**.
- Siguiente: (1) restringir a calzada (excluir áreas pavimentadas contiguas que no son vialidad); (2) referencia manual
  independiente en `/anotar.html` y `python3 -m platinus.validacion areas`.

### Iteraciones de restricción a calzada (misma imagen, segmentador clásico)
| Versión | Método | asfalto_m2 (calzada) | pavimento contiguo m² | Evidencia |
|---|---|---|---|---|
| v1 | zona ±25 m + ampliación | 22,201 | — | `oam-periferico-clasico-v1.jpg` (incluye estacionamientos) |
| v2 | envolvente lanes×3.6 m OSM | 8,815 | 12,578 | `-v2.jpg` (recorta carriles exteriores reales) |
| **v3** | **ancho medido en imagen** (transectos c/2 m, mediana móvil 80 m) | **12,300** | 9,093 | `-v3.jpg` |
Ancho de calzada medido (mediana por vía OSM): 14.0–21.1 m. v3 visualmente coherente; muescas por vehículos/sombras en el
tramo oriente (posible subestimación local). **Error aún no cuantificado**: falta referencia manual independiente.

### Prueba de referencia digitalizada por IA (recorte r05, 70 × 70 m) — 2026-12-01
- Herramienta: `scripts/referencia_visual.py` (recortes con cuadrícula de 10 m → vértices en píxeles → GeoJSON).
- Resultado en r05: referencia 1,771 m², algoritmo v3 1,647 m² (−7.0 %), **IoU 0.644**. Comparación: `docs/evidencias/ref-visual-r05.png`
  (verde ambos, azul solo algoritmo, naranja solo referencia).
- Conclusión: la digitalización visual por IA tiene ±1–2 m de error en bordes (≈ ±10–15 % del área): **no sirve como
  referencia para demostrar error < 5 %**. Se requiere referencia humana cuidadosa (zoom alto) o medición de campo.
- Defecto del algoritmo detectado: **sombras de árboles** sobre la calzada se clasifican como no-asfalto → huecos
  (subestimación). Corrección en curso (rellenar sombras acotadas por asfalto a ambos lados del transecto).
