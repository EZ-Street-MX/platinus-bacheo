# TASKS — por prioridad

Leyenda: `[ ]` libre · `[~] (agente, fecha)` en curso · `[x]` hecho

## P0 — Fundamentos
- [ ] P0-1 Confirmar stack (Python 3.11+, GeoPandas/Shapely 2/pyproj; UI web ligera) → `docs/DECISIONS.md`
- [ ] P0-2 Esqueleto: `pyproject.toml`, `src/platinus/`, `tests/`, `ruff`, `pytest`
- [ ] P0-3 Módulo geometría: área sin doble conteo, buffer de ancho variable, pruebas analíticas
- [ ] P0-4 Fuente OSM: búsqueda por nombre (normalización + fuzzy) vía Overpass con caché y fixtures

## P1 — Cálculo
- [ ] P1-1 Inferir carriles/anchos (OSM + reglas) con banderas de incertidumbre
- [ ] P1-2 Polígono de rodamiento: tramos, curvas, intersecciones, exclusión de camellones
- [ ] P1-3 Cruce con INEGI (entorno urbano: recubrimiento, banqueta, camellón)
- [ ] P1-4 Reporte por vialidad (CSV/JSON) con fuente y fecha por cifra

## P2 — Imágenes e IA
- [ ] P2-1 Evaluar fuentes de ortofotos (GSD, fecha, licencia)
- [ ] P2-2 Pipeline de teselas + segmentación asfalto/concreto; dataset de validación manual

## P3 — Interfaz y validación
- [ ] P3-1 UI: búsqueda + mapa + tabla + exportación
- [ ] P3-2 Validación con mediciones de campo de vialidades de referencia
