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

## 7. Revisión 2026-12-01: condición de AUTOMATIZACIÓN COMPLETA (decisión del usuario)
El usuario solo escribe el nombre del bulevar. **Quedan fuera del núcleo**: video, dron, campo, anchos o puntos manuales,
trazado/corrección de polígonos, descargas manuales, solicitudes a dependencias y servicios de pago. El modo híbrido
(puntos de control) se conserva como **opcional**, no como camino principal.

### Núcleo automático propuesto (en evaluación con PoC)
Estimador multifuente por tramo, sin intervención: geometría OSM (eje, sentidos, cruces) + ancho estimado por
(a) desmezcla espectral Sentinel-2 10 m (PoC en curso), (b) derecho de vía entre huellas de edificios abiertas (PoC en curso),
(c) carriles/clase OSM, (d) modelo de ancho calibrado con los tramos donde hay imagen de alta resolución abierta (OAM) y,
cuando aparezcan, otras imágenes abiertas → **ancho con intervalo de incertidumbre** por tramo. Donde exista imagen
abierta de alta resolución, el modo automático por IA (v5.1) sustituye la estimación.

### Evaluación de la propuesta Google Earth (IA sobre sus imágenes → polígonos → medir)
- **Técnicamente**: viable; PLATINUS ya hace segmentación → polígonos → m² sobre cualquier imagen georreferenciada.
- **Legalmente**: los términos de Google Earth/Maps prohíben la extracción automatizada (scraping/descarga de teselas) y la
  creación de datos derivados (trazado) de su contenido; el uso personal no comercial **no** exime de esas cláusulas
  (verificación de cláusulas exactas: issue #94). **Descartado como fuente de imágenes para procesamiento automático.**
- **Sí permitido**: Google Earth como **visor** de los KML/KMZ que PLATINUS ya exporta (revisión visual humana opcional).
- **Alternativa distinta del mismo ecosistema**: *Google Earth Engine* (plataforma de análisis, gratuita para uso no
  comercial/investigación con registro) permite procesar Sentinel-2/Landsat legalmente a escala ciudad; no aporta imágenes
  submétricas de Hermosillo. Se evalúa solo si el procesamiento local de Sentinel-2 resulta insuficiente.

### Expectativa honesta
Con fuentes 100 % automáticas, gratuitas y legales, hoy **no existe** imagen submétrica abierta de toda Hermosillo. La
precisión del núcleo automático dependerá de los PoC (Sentinel-2 ≈ métrica). Se reportará el error medido; no se afirmará
< 5 % sin validación independiente.

## 8. Conclusión de las pruebas de concepto (2026-12-01)
Bajo las condiciones indispensables (automático, gratuito, legal, sin trabajo manual), se probaron con datos reales:
huellas de edificios (negativo), Sentinel-2 sub-píxel (MAE 5–6 m, negativo para medir), INEGI WMS ortofotos (≈6–7 m/px,
negativo), Satellogic EarthView (sin cobertura), Esri/Google (prohibido el procesamiento automático). **Ninguna de las fuentes
revisadas cumple las cuatro condiciones a la vez** (no implica que se hayan agotado todos los archivos posibles; ver
`docs/research/propuesta-chatgpt.md`). Overture Transportation tampoco aporta anchos (43 de 58,988 segmentos).

Decisión técnica:
1. **Medición real (IA v5.1)** automática donde exista imagen abierta submétrica (hoy: tramo OAM del Periférico Sur); el
   sistema vigila nuevas imágenes abiertas (STAC de OAM, Maxar Open Data, EarthView) y las usa sin intervención.
2. **Resto de la ciudad: estimación automática con incertidumbre explícita**, nunca presentada como medición; el modelo
   carriles×ancho subestimó −49.6 % en el único tramo con verdad de imagen, por lo que su intervalo debe reflejarlo.
3. La única vía para < 5 % en toda la ciudad sin relajar condiciones sería la publicación futura de imagen abierta;
   relajar una condición (p. ej. una ortofoto aportada una vez, o puntos de control) es decisión del usuario.
