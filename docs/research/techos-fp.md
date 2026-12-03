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

## Independencia de la evaluación (actualizado 2026-12-03)
- Microsoft GlobalMLBuildingFootprints (ODbL, 2026-02-03; quadkeys 023120210/201/203, en `data/huellas_ms/`, fuera de git),
  recortadas al bbox de Hermosillo: 212 942 huellas (OSM: 5 822). Se usan como negativos independientes (erosión 1.5 m).
  `ms_todas` = todas; `ms_no_osm` = solo las que NO intersecan huellas OSM (lo que `osm` no puede conocer).
  Comando: `python scripts/eval_techos.py --particion evaluacion --ref-ms data/huellas_ms/ms_hermosillo.geojson --json ...`.
- Las huellas MS son detección automática (ML) de imágenes actuales: tienen errores propios y fecha ≠ 2010 (obra nueva ⇒ FP
  aparente). Es negativo "probable", no verdad de campo.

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

## Contra huellas Microsoft, `evaluacion` (FP % de m² de huella; IC95 bootstrap de calles)
| | base | geom | osm | osm+geom |
|---|---|---|---|---|
| MS todas, FP ent (neg. 71 819 m²) | 27.06 (4.5-52.7) | 9.45 (1.1-20.0) | 21.69 (4.2-40.1) | 8.26 (1.0-17.0) |
| MS todas, FP cor | 39.32 (6.7-66.9) | 38.07 (6.5-64.9) | 34.28 (5.9-55.5) | 33.29 (5.8-54.1) |
| MS no mapeadas en OSM, FP ent (neg. 60 042 m²) | 24.12 (5.0-47.2) | 9.15 (1.2-20.7) | 24.12 (5.0-47.2) | 9.15 (1.2-20.7) |
| MS no mapeadas, FP cor | 35.89 (6.4-63.0) | 34.82 (6.3-61.5) | 35.89 (6.4-63.0) | 34.82 (6.3-61.5) |
| OAM recall (n=1) | 0.982 | 0.978 | 0.954 | 0.950 |

## Lectura honesta
- `osm` (independiente, MS todas): FP ent 27.1 -> 21.7 %, FP cor 39.3 -> 34.3 %, IC95 casi totalmente solapados; sobre lo
  no mapeado en OSM no cambia nada (24.1 %, idéntico por construcción). Es decir, solo quita el FP donde OSM ya tenía el
  edificio (5 822 huellas vs 212 942 de MS: ~3 % de cobertura), y el recall OAM cae 2.8 pts. **No se activa por defecto.**
- `geom`: FP ent cae (27.1 -> 9.5 % MS) pero es el artefacto de banda: dentro del corredor FP cor 39.3 -> 38.1 % (IC
  solapados; 35.9 -> 34.8 % en no mapeadas). Barrido en `ajuste`: FP cor 477 -> 463-468 m², rechazando 1.3-5.4 k m² de
  asfalto del corredor. Resultado negativo.
- Mejor fuente para producción: usar huellas MS (213 k) como máscara `techos=` en vez de OSM (pendiente: no evaluable con MS
  como referencia, requeriría otra fuente independiente; OSM sería ahora la independiente, pero con solo 5.8 k huellas).
- Escala: FP cor en `ajuste` = 477 m² sobre 282 721 m² de asfalto (0.17 %); los porcentajes son sobre el área de huellas.
- Decisión: todo **apagado por defecto**; `PLATINUS_TECHOS=osm` experimental.
