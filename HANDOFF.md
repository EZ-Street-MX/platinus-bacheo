# HANDOFF — última sesión

**Agente:** Claude Code · **Fecha:** 2026-12-01 · **Rama:** `claude/platinus-repo-optimization-j69fsp` → `main`

## Estado
- #42 listo para revisión: edición geométrica manual con comparación de m² pavimentados, persistencia y exportación.
- App completa en código: búsqueda por nombre (índice OSM local), estimación cartográfica, medición por ortofoto
  (clásico o ONNX), mapa con capas, correcciones, lotes paralelos ≤50, proyectos con historial, presupuesto de bacheo,
  exportación Excel/CSV/GeoJSON/KML/PDF, herramienta de anotación y de validación. 116 pruebas.
- Codex integró #16–#19, #23, #26, #33, #35, #37, #39, #40. Cola `agente:codex` vacía.
- Modelo ONNX (#34): IoU vialidad 0.316 (clásico 0.189) en imágenes OpenEarthMap de Chicago/Bogotá; no distingue
  asfalto de concreto; no validado en Hermosillo. Predeterminado: clásico.

## Resultados reales (solo cartográficos, anchos supuestos NOM-004)
Ver tabla en historial git de este archivo / `python3 -m platinus "<bulevar>"` (9 bulevares en ~4 s).

## Cómo ejecutar
`pip install -e ".[dev]"` · `python -m scripts.build_index --pbf data/sonora.osm.pbf` · `uvicorn platinus.api:app` ·
Docker: `docs/PUBLICACION.md`.

## Bloqueo principal
**Ortofoto real (GeoTIFF ≤ 30 cm/px)** de Hermosillo: sin ella no hay medición real ni margen de error.
Borrador de solicitud a IMPLAN en issue #4. Prohibido extraer imágenes de Google/Bing/Mapbox.

## Siguiente IA debe
1. Con ortofoto: subir → anotar 5–10 tramos de referencia (`/anotar.html`) → `/api/medir` clásico y ONNX →
   `python3 -m platinus.validacion areas` → elegir segmentador por error medido → ajustar ONNX con etiquetas locales.
2. Publicar en Hugging Face Spaces cuando el usuario tenga cuenta.

## Robustez sintética del segmentador (2026-12-01, claude) — `tests/test_medicion_robustez.py`
- `raster.recortar` usa la malla propia si la imagen ya está en EPSG:32612 sin rotación (antes −4.3 % a 0.3 m/px por remuestreo). Otro CRS sigue remuestreando (borde ±~1 px).
- Mediana previa 5×5 (`SEG_MEDIANA_PX`) solo en saturación y confirmación de vegetación: σ=12 → −1 %, σ=20 → −5 % (antes −54 %/−98 %). Elementos <~3 px pueden perderse; con GSD ≥1 m bajar a 3 o 1.
- Todo sintético; falta validar con JPEG/ortofoto real.

## Integración multiagente (2026-12-01, claude) — rama `claude/integracion-fase2` (159 pruebas OK en Docker)
- Une: precisión de zona (`asfalto_toca_borde_zona`, ampliación local), ONNX (`PLATINUS_ONNX_PROVIDERS`, aumentos, `--robustez`), seguridad (auth/overpass), UI (etiquetas estimado vs medido), investigación (`docs/research/ortofotos_hermosillo.md`, `docs/GPU.md`).
- Sin medir en ONNX real (no hay pesos ni imágenes). GPU: AMD sin CUDA; recomendado CPU primero, DirectML opcional (requiere Python en host).
- Pendiente seguridad: límite de píxeles GeoTIFF (raster.py), tope respuesta Overpass, CSP, registro .json corrupto da 500.
- Docker/instalación va aparte: `claude/docker-instalacion`.
