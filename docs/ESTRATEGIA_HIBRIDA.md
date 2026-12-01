# Estrategia híbrida de PLATINUS (sin depender de ortofotos gubernamentales)

Fecha: 2026-12-01 · Autor: Claude (dirección técnica) · Estado: aprobada para implementación.

## 1. Diagnóstico (datos reales del índice OSM de Hermosillo, snapshot 2026-11-19)
| Atributo en vías principales (1,982 ways) | Con dato |
|---|---|
| `width` (ancho) | **0** |
| `lanes` (carriles) | 574 (29 %) |
| `surface` | 652 (33 %) |
| Polígonos de calzada `area:highway` (toda la ciudad) | 6 |

Conclusión: la geometría de ejes (trazo, curvas, sentidos, cruces) es buena; **el ancho real no existe en ninguna fuente
gratuita**. Ninguna combinación de fuentes cartográficas da < 5 % sin medir el ancho en algún punto. La pregunta correcta
no es "qué fuente tiene el ancho" sino **cómo medir el mínimo número de anchos, de forma legal, rápida y reutilizable**.

## 2. Decisiones (y objeciones a propuestas)
1. **Google Earth Pro**: útil para *ver*, pero sus términos (Google Maps/Earth Additional Terms) restringen extraer o
   trazar contenido para crear datos derivados (verificación exacta de cláusulas: issue ChatGPT). **No se automatiza nada
   contra Google Earth** y no se basa el flujo en trazar sobre sus imágenes. PLATINUS exporta/importa **KML/KMZ neutro**,
   que el usuario puede abrir en Google Earth, QGIS o cualquier visor; qué imagen use para revisar es su decisión.
2. **Mejor alternativa legal para medir anchos: OpenStreetMap con su editor iD.** Las imágenes Esri World Imagery,
   Bing y Maxar están **autorizadas expresamente para trazar en OSM**. Medir el ancho en iD y guardarlo como `width`
   (o dibujar `area:highway`) es legal, gratuito y reutilizable: PLATINUS lo lee automáticamente al reconstruir el índice
   (los datos quedan públicos bajo ODbL, aceptable para este uso). Guía: `docs/MAPEO_OSM.md`.
3. **Medición en campo** (distanciómetro láser o cinta) en los mismos puntos de control: la más precisa e independiente;
   sirve además como **validación** (el único camino honesto a < 5 %).
4. **Puntos de control mínimos**: el sistema propone dónde medir (cambios de carriles OSM, enlaces, cruces, curvas,
   extremos) y solo pide anchos ahí; interpola entre ellos sobre el eje curvo, por calzada.
5. **Fuentes complementarias a investigar** (no bloquean): Overture Maps (transporte; mayormente derivado de OSM),
   Microsoft Road Detections (ejes, ODbL), INEGI LiDAR/MDE (bordillos e intensidad si la densidad lo permite),
   Mapillary/KartaView (superficie y, con fotogrametría OpenSfM, posibles anchos), EarthView (1 m, solo contexto).
6. **Ortofoto/dron** sigue siendo el modo de mayor precisión, pero **opcional**.

## 3. Arquitectura: un solo motor de bordes, tres modos
```
eje OSM (corridor) ──► modelo de bordes por calzada  L(s), R(s)   [platinus/hibrido.py]
                         ▲ fuentes de puntos de control, por prioridad:
                         │  1 medición de campo / KML corregido (manual)      → "medido"
                         │  2 ortofoto: anchos por transectos (calzada/contexto) → "medido (imagen)"
                         │  3 OSM width / area:highway                          → "medido (OSM)"
                         │  4 OSM lanes × ancho de carril (supuesto)            → "estimado"
                         └─ interpolación entre puntos (sobre el eje curvo), por lado y por calzada
                         ──► polígono de calzada − camellón − exclusiones − cruces duplicados
```
- **Automático** = fuente 2 (pipeline v5.1 actual, sin cambios).
- **Híbrido** = fuentes 1+3 (+2 donde haya imagen) con interpolación; tramos sin control quedan "estimado".
- **Estimado** = fuente 4 (pipeline cartográfico actual, sin cambios).
Cada m² se etiqueta **medido / inferido / estimado / incierto** según la fuente que lo define; todos los modos producen mapa,
Excel, KML, GeoJSON, PDF y presupuesto (se reutilizan `export`, `kml`, `reporte`, `budget`, `ciudad`, `lotes`).

## 4. Reutilización
`corridor` (ejes, sentidos, cruces, fusión de nombres), `area` (buffers, materiales), `calzada`/`contexto` (transectos, bordes),
`correcciones` (ediciones geométricas), `kml`, `export`, `ciudad`, `lotes`, `validacion`, `escenas` — nada se reescribe.

## 5. Validación (Periférico Sur, ortofoto OAM CC BY)
Comparar Estimado vs Híbrido(k puntos de control) vs Automático: error de área, distancia de bordes (Hausdorff/medio),
camellón, curvas/cruces, tiempo y nº de puntos manuales. Los puntos de control de prueba se toman de la medición por imagen
(simulación), por lo que **mide consistencia con la imagen, no exactitud**; la exactitud exige referencia independiente
(campo o trazo humano). No se afirma < 5 % sin ella.

## 6. Reparto
| Componente | Responsable |
|---|---|
| `platinus/hibrido.py` (modelo de puntos de control, propuesta de ubicaciones, interpolación, modos y etiquetas) + validación por k puntos | Claude |
| Intercambio KML/KMZ (exportar bordes, transectos y puntos propuestos; importar correcciones con emparejamiento) + UI de puntos de control y selector de 3 modos | Codex |
| Lectura de `width`/`area:highway` OSM como fuente 3 en índice y motor; `docs/MAPEO_OSM.md` | Codex |
| Investigación: términos Google Earth, permisos de trazado OSM, Overture, Microsoft roads, INEGI LiDAR, Mapillary/OpenSfM | ChatGPT |
| Descarga y prueba de LiDAR INEGI / Overture / EarthView para Hermosillo | Claude local |
