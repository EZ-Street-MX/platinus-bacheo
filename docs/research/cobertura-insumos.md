# Cobertura de insumos INEGI (ortofoto 2010 1 m, MDS/MDT 1.5 m)

Fecha: 2026-12-03. Scripts: `scripts/cobertura_insumos_51.py` (51 vías), `scripts/cobertura_insumos.py` (red completa).
Datos: `docs/evaluacion/cobertura_insumos_51.csv`. Huella = extensión del raster (puede incluir collar sin datos): la cobertura es una **cota superior**.

## 51 vías prioritarias (386.2 km de eje OSM)
- **Ortofoto INEGI 2010 (41 hojas registradas): 51/51 vías con 0 m sin cobertura.** Ninguna vía queda `sin_imagen` por falta de hoja.
- **MDS+MDT 1.5 m (16 hojas):** 15 vías con tramos sin cobertura, **55.9 km (14.5 %)** del eje; 36 vías completas.
  Peores: Mazatán 100 % sin, Leandro P. Gaxiola 85 %, Progreso 65 %, Américas 63 %, Monteverde 53 %, Reyes 50 %, Pina 46 %.
  Las demás: ver `sin_mds_m`, `tramos_sin_mds` y `ejemplo_mds` (lat,lon de tramos) en el CSV.
- Estas vías no tienen MDS: el motor v7 debe tratarlas sin la restricción por altura (solo imagen), sin reclamar mejora por MDS.

## Descarga
- Catálogo INEGI consultado en los 25 puntos faltantes (cada ≤1.5 km de eje): **no existe MDS/MDT 1.5 m (edición 2020) para esas hojas**; solo lo ya descargado.
- Existe **LiDAR 5 m (2011-2012)** para H12D41A3 (Mazatán), H12D41A4 y H12D41B3. Descargado (ASCII superficie+terreno, 6 ZIP, ≈50 MB) en
  `data/mds5m/lidar5m_{superficie,terreno}_<hoja>.zip`. Resolución 5 m: demasiado gruesa para bordes de calzada (ancho típico 8-14 m);
  útil solo para detectar edificios/desniveles grandes. **No** se integró ni se evaluó; no usar para afirmar medición.
- Fuente: INEGI, www.inegi.org.mx (libre uso con atribución).

## Red completa (mancha urbana, 18,244 vías OSM vehiculares, 4,260 km; sin `track`)
Sin ortofoto 253 km (5.9 %); sin MDS+MDT 1,062 km (24.9 %). No se descargó nada fuera de las 51 por cambio de alcance.
Las vías sin ortofoto de esa lista se marcarán `sin_imagen` tras consultar el catálogo (pendiente; no ejecutado).

## Regla para el poblador
Vía o tramo sin ortofoto → `sin_imagen` → solo **estimado con incertidumbre explícita**, nunca medido.
