# Ciudad completa: medición v7 de todas las vialidades nombradas

Estado: lote en curso (ver `data/resultados/v7/_progreso_ciudad.json`).

## Inventario (`scripts/inventario_ciudad.py`, índice OSM local, BBOX_CIUDAD, 2026-12-03)
km de ejes OSM (cada sentido de calzada doble cuenta aparte); `service`/`track` excluidos (no son vía pública).

| Clase | Vías | km | km de las 51 prioritarias |
|---|---|---|---|
| troncal | 18 | 174.1 | 23.1 |
| primaria | 23 | 221.8 | 142.0 |
| secundaria | 32 | 177.2 | 82.5 |
| terciaria | 110 | 281.0 | 60.2 |
| residencial | 5033 | 2229.0 | 65.3 |
| **Nombradas** | **5216** | **3083.1** | **373.1 (12.1 %)** |
| Sin nombre (vehiculares) | — | 701.8 (residencial 610.6) | cubiertas por el lote `v7_sinnombre` |

## Descargas
`python scripts/descargar_hojas_ciudad.py`: 41 hojas INEGI 1 m (2010) y MDS/MDT 1.5 m de todo el BBOX; reanudable.

## Lote
- Cola: `data/resultados/_cola_ciudad.json` (clase mayor a menor, luego longitud).
- Trabajadores persistentes (`scripts/poblar_ciudad.py`): un proceso mide 20 vías (índice y ortofotos se cargan una vez).
- Reanudar tras reinicio (omite lo ya medido):
  `cd <repo> && PLATINUS_DATA_DIR=<repo>/data PLATINUS_INDICE_OSM=<repo>/data/indice_hermosillo.sqlite nohup setsid python scripts/poblar_ciudad.py --n 3 > data/resultados/v7/_lote_ciudad.log 2>&1 &`
- Errores: `data/resultados/v7/_errores.csv`; tiempos: `_tiempos.csv`.
- Resumen (desduplicado por unión de geometrías, no suma): `python scripts/resumen_ciudad.py` →
  `data/resultados/_ciudad_resumen.json`; luego `python scripts/capa_ciudad.py` (teselas).
