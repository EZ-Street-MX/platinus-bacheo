# Mapillary 2023+ en toda Hermosillo

Fecha de consulta: 2026-12-03/04. Fuente: API Graph de Mapillary (`/images`, `start_captured_at=2023-01-01`).
Script: `scripts/mapillary_ciudad.py` (`meta`, `cobertura`, `thumbs`; reanudable, token solo por env `MLY`).
Datos (fuera de git): `data/mapillary/_ciudad/` (`celdas/*.json` por celda, `imagenes.parquet`, `thumbs/<id>.jpg`).

## Metodología
- Red: 18 277 ways OSM de `data/indice_hermosillo.sqlite` (4 284 km, incluye `service`, `track`, `motorway`).
- 3 216 celdas de 0.004° (~400 m) que tocan la red (margen 30 m); ninguna saturó el límite de 2 000 (sin subdivisión).
- Imagen asignada a la vía más cercana ≤ 25 m (39 755 de 40 204). Cobertura = estaciones cada 50 m con una foto
  asignada a ≤ 25 m, ponderadas por longitud. Es presencia de foto, no calidad ni utilidad para medir.

## Resultados (`docs/evaluacion/mapillary_cobertura_ciudad.csv`)
- 40 204 imágenes únicas 2023+; 0 panorámicas. Por año: 2023 = 34 018 (casi todo oct-2023), 2025 = 5 737; no hay 2024.
- **246.4 km de 4 284.1 km (5.8 %) con fotos 2023+.** Sin `service`: 223.6 de 3 940.9 km (5.7 %).
- Con nombre: 212.2 de 3 227.1 km; sin nombre: 34.2 de 1 057.1 km.
- Por jerarquía: primary 48.1/282.6 km, trunk 32.6/121.3, secondary 42.1/220.9, tertiary 40.2/327.1,
  residential 52.4/2 559.3, motorway 0/75.3.
- Las filas del CSV son por nombre de vía (todas sus ways) o `sin_nombre:<way_id>`. 639 filas con cobertura ≥ 50 %
  (192.5 km), 59 de ellas con nombre. Las 51 vías prioritarias coinciden con `docs/evaluacion/mapillary_cobertura.csv`.

## Miniaturas
Solo vías con cobertura ≥ 50 %, no panorámicas, máx. 1 foto cada 10 m por secuencia: **11 488 fotos, 2.92 GB**
(0 fallos). Las URL caducan: el script re-consulta la miniatura por id si falla.

## Ancho por tramo (método v2, sin cambios) — 2026-12-04
`scripts/mapillary_ciudad_medir.py` (reanudable) -> `data/resultados/mapillary_ciudad/<grupo>.geojson`; resumen en
`docs/evaluacion/anchos_mapillary_ciudad.csv`; capa «Ancho actual (fotos 2023+)» en vista Ciudad (`/api/mapa/mapillary/ciudad`).
Excluye estaciones a <= 30 m de las 51 (sus `*_cobertura.geojson`): casi toda la cobertura >= 50 % de la ciudad es de las 51.
Resultado: 627 grupos procesados, 20 con tramos, 331 tramos de 50 m (311 completos). Sentidos por el eje del grupo
(`corridor.asignar_sentido`); ways `*_link`/sin sentido se omiten. Sesgo conocido +21 % vs 2010 (n=12): referencia relativa,
NO m² medido. Valores atípicos (> 25 m) en `service`/cruces/estacionamientos no se filtraron (no se cambió el método).

## Licencia y atribución
Imágenes bajo CC BY-SA 4.0: atribuir "Imágenes © Mapillary y sus contribuyentes, CC BY-SA 4.0"
(https://www.mapillary.com/) y compartir derivados con la misma licencia. Uso educativo no comercial.
La red vial es © OpenStreetMap contributors (ODbL).
