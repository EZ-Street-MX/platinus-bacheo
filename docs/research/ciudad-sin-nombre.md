# Vías vehiculares sin nombre (mapa 100 % de Hermosillo)

Fuente: `data/sonora.osm.pbf` (snapshot OSM 2026-11-19, © OpenStreetMap contributors, ODbL), BBOX_CIUDAD.
Sin nombre = sin `name` ni `alt_name`. Motor por nombre (`unificada`) no las alcanza; el índice sqlite descarta
las que no tocan una vía nombrada, por eso `platinus/sin_nombre.py` lee el PBF (`data/sin_nombre/extraccion.json`).

## km por clase (ways completos que tocan el bbox; incluye periferia rural)
| clase | km sin nombre | km con nombre |
|---|---|---|
| residential | 1180.9 | 2174.3 |
| unclassified | 604.8 | 67.4 |
| tertiary | 56.9 | 299.8 |
| secondary | 32.1 | 192.7 |
| primary_link | 13.6 | 3.0 |
| trunk_link | 13.6 | 2.0 |
| motorway_link | 8.1 | - |
| primary | 5.3 | 265.4 |
| secondary_link / tertiary_link | 3.5 / 2.0 | 0.1 / 0.1 |
| trunk | 3.3 | 119.4 |
| living_street | 0.4 | 2.3 |
| **medidas (total)** | **1924.5** | |
| EXCLUIDAS service | 810.9 | 29.9 |
| EXCLUIDAS track | 337.0 | 0.9 |

service/track/road (no vía pública vehicular) se cuantifican y no se miden. `unclassified` incluye mucha
terracería periférica: se mide igual y el motor lo reflejará como incierto/no confirmado.

## Método
- Componentes conexos por clase (nodos compartidos), troceados por crecimiento BFS a ≤ 2 km (ways > 2 km se
  parten por vértice; 26 trozos quedan hasta 3.6 km por separación entre vértices). 3526 vías sintéticas,
  id estable `sin-nombre-<clase>-<sha1 de way_ids, 8>`.
- Medición: `sin_nombre.medir` parchea `corridor.identificar` mientras dura la medición y llama a
  `unificada.medir_auto` (misma cadena v3–v7, modo congelado: ortofotos locales, sin descargas/calibración).
- Cruces con vías nombradas: se registran en `cruces` del corredor. Doble conteo: `compartida_nombradas_m2`
  y `neta_exclusiva_m2` = neta menos intersección con la geometría neta de `data/resultados/v7/*.json`.
  Se calcula con lo que exista al medir; repetir al terminar el lote nombrado: `--marcar`.
- Limitación: `longitud_corredor_m` puede ser 0 en tramos de un solo sentido (enlaces); usar `superficie_*`.

## Lote
- Salida `data/resultados/v7_sinnombre/<id>.json`, `_progreso.json`, `_errores.csv`, `_log.txt`.
- Lanzado con nohup, PID 2958 (1 proceso). Ritmo medido ~8 s/vía (enlaces primero; orden por clase/longitud):
  estimación ~8 h (3524 vías); residential puede variar.
- Reanudar (salta lo ya hecho):
  `PLATINUS_DATA_DIR=<repo>/data PLATINUS_INDICE_OSM=<repo>/data/indice_hermosillo.sqlite nohup python3 scripts/poblar_sin_nombre.py >> data/resultados/v7_sinnombre/_log.txt 2>&1 &`
- Estado: `cat data/resultados/v7_sinnombre/_progreso.json`.
