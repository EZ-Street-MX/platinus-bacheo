# Rechazo de techos grises (FP del segmentador), 2026-12-03

Código: `platinus/techos.py` (flag `PLATINUS_TECHOS` = `osm` | `geom` | `osm+geom`; **apagado por defecto**), enganche en
`SegmentadorClasico.clasificar` y `medicion._medir_zona` (máscara por tesela), evaluación `scripts/eval_techos.py`
(salida: `docs/evaluacion/banco/resultados_techos_evaluacion.json`), tests `tests/test_techos.py` (sintéticos).
Caché local de huellas: `python -c "from platinus import techos; techos.construir_cache()"` (5822 huellas OSM de `sonora.osm.pbf`).

## Variantes
- `osm`: asfalto dentro de huella OSM -> OTRO. Sin huellas locales no hace nada (no inventa).
- `geom` (sin huellas): asfalto a > 14 m del borde del prior, o lóbulo lateral (> 8 m del prior) con área < 2500 m²,
  rectangularidad ≥ 0.8 y alargamiento ≤ 3 -> DESCONOCIDO (incierto). La conectividad al prior ya existía. "Sombra
  adyacente" no se implementó (sin evidencia de que ayude).

## Independencia de la evaluación
- Microsoft GlobalMLBuildingFootprints: `minedbuildings.z5.web.core.windows.net` **bloqueado** por el proxy (HTTP 403, 2026-12-03).
  No hay segunda fuente de negativos. El motor `osm` no puede evaluarse con huellas OSM: su FP = 0 es **por construcción**, no evidencia.
- Sí es evaluable `geom` con OSM (no las usa). Al obtener MS: `python scripts/eval_techos.py --ref-geojson ms.geojson`
  (FeatureCollection 4326, `clase`=no_asfalto), sin tocar `particion.json`.

## Resultados, partición `evaluacion` (26 ventanas / 9 calles, 1 m INEGI 2010; `geom` ajustado solo en `ajuste`)
FP ent = asfalto en huellas OSM (erosión 1.5 m) dentro de 40 m del eje (definición del banco); FP cor = igual dentro de 18 m.
IC95 bootstrap de calles. Superficie cambiada = % de m² de asfalto del corredor que difiere de `base`.
| | base | geom | osm* | osm+geom* |
|---|---|---|---|---|
| FP ent, % m² huella (4931 m² base de 19 847 m²) | 24.85 (3.7-56.0) | 4.78 (0.3-11.6) | 0 (por constr.) | 0 (por constr.) |
| FP cor, % m² huella | 45.92 (4.6-80.1) | 43.79 (4.3-76.6) | 0 (por constr.) | 0 (por constr.) |
| OAM (n=1) IoU / prec. / recall | 0.744 / 0.754 / 0.982 | 0.750 / 0.763 / 0.978 | 0.724 / 0.750 / 0.954 | 0.729 / 0.758 / 0.950 |
| % superficie cambiada (corredor) | 0 | 0.62 | 0.44 | 1.04 |
| tiempo por ventana (0.16 km²) | 0.12 s | 0.13 s | 0.12 s | 0.13 s |
(*) no independiente. En `ajuste` (22 ventanas): FP ent base 18.67 % (7.0-60.9) -> geom 2.99 %; FP cor 25.4 % -> 24.9 %.

## Lectura honesta
- La caída de FP ent de `geom` (24.9 -> 4.8 %) es casi toda **artefacto de banda**: el corte a 14 m del prior elimina
  asfalto en 18-40 m del eje, fuera del corredor que se mide en producción. Dentro del corredor FP cor apenas baja
  (45.9 -> 43.8 %, IC95 solapados). Barrido sobre `ajuste` (3x2x2x2 combinaciones de núcleo/área/rectangularidad/alargamiento):
  FP cor 477 -> 463-468 m² sin importar parámetros, rechazando 1300-5400 m² de asfalto del corredor (probablemente vial).
  Criterio geométrico sin huellas: **resultado negativo**.
- Escala: FP cor en `ajuste` = 477 m² sobre 282 721 m² de asfalto del corredor (0.17 %); el 45.9 % es sobre el área de huellas
  (pocas: 19.8 k m²), no sobre la superficie medida.
- `osm`: quita todo FP contra OSM por construcción; recall OAM 0.982 -> 0.954 (-2.8 pts, < 3 pero n=1, OAM es del mismo
  método y de 2020: puede ser la OAM la que marca techos o huellas OSM nuevas sobre pavimento 2010; no se distingue).
  Cobertura OSM baja (5822 huellas en toda la zona): el beneficio real depende de cuántos techos estén mapeados.
- Decisión: **apagado por defecto** (ni `osm` ni `geom` aceptados). `osm` solo se podrá aceptar con huellas MS (u otra
  independiente) que muestren caída de FP real. `geom` descartado. Usar `PLATINUS_TECHOS=osm` experimental.
