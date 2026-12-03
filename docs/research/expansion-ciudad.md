# Expansión urbana a escala ciudad (estimado, no medición)

Fecha: 2026-12-03 · Código: `platinus/expansion.py`, `scripts/expansion_ciudad.py`, `tests/test_expansion.py`.
Salidas (datos fuera de git): `data/resultados/reciente_ciudad/{zona_expansion,celda_<ix>_<iy>}.geojson` (celdas de 5 km);
en git: `docs/evaluacion/expansion_ciudad.csv` y `expansion_ciudad_resumen.json`.

## Método
1. Compuestos S2 (mediana mar-jun) 2017 y 2025 ya cacheados (rejilla 1971x2200 px de 10 m = 433.6 km2, cubre la mancha urbana).
2. Puntaje de cambio = raíz de la suma de z² robustos (mediana/MAD de la ciudad) de Δbrillo, ΔNDVI, ΔBSI, ΔNDBI, dividido entre 2.
   Píxel candidato: puntaje > 3 y NDVI 2025 < 0.5; densidad local (ventana 150 m) > 0.25; cierre morfológico; componentes >= 2 ha.
3. Ways OSM vehiculares (con y sin nombre; excluye track/peatonales) se parten en tramos de ~50 m; "post-2017" si >= 50 % de sus
   muestras caen en la zona.
4. Estimado por tramo con la lógica de `platinus/vias_nuevas.py`: AnchoS2 (desmezcla "integral menos fondo", MAE ~6 m) con intervalo,
   tope por derecho de vía MGN 2020; one-way de vías principales = mitad del ancho total. Sin Mapillary (la caché cubre solo las
   vecindades de las 51 vías, no la ciudad). Tramos sin evidencia de calzada (`sin_evidencia_calzada`) no aportan m2.

## Resultado (umbral z=3, conservador)
| Concepto | Valor |
|---|---|
| Zona de expansión 2017-2025 | 9.8 km2 (2.3 % de la rejilla) |
| Red vehicular OSM en la rejilla | 3,640 km |
| Tramos post-2017 | 23.3 km (0.64 % de la red); 16.5 km sin evidencia de calzada en S2 |
| m2 estimados (mín – est – máx) | 32,960 – 53,398 – 85,492 (residential 19 k, service 10 k, primary 8 k, trunk 6 k) |

## Limitaciones (importantes)
- **"Antes" es 2017, no 2010.** Landsat 5 existe en Element84/MPC (LT05 2010, nubes 0 %), pero los píxeles no son accesibles aquí:
  `usgs-landsat` (S3) es requester-pays (403) y `landsateuwest.blob.core.windows.net` está bloqueado por el proxy. Por tanto el
  crecimiento 2010→2017 NO se detecta; con Landsat 5 (30 m) se podría extender. El "antes" 2010 se probó con la textura (desv.
  del gris en 10x10 px) de las 41 hojas INEGI 1 m: no separa tramos nuevos de viejos (a umbral 14, 41 % vs 43 %), descartada.
- **Muy sensible al umbral y sin verdad terreno**: z=2.0 → 49.5 km2 de zona, 184 km (5.1 %), 0.51–1.21 M m2; z=2.5 → 22 km2,
  56 km (1.5 %), 0.11–0.27 M m2; z=3.0 → 9.8 km2, 23 km (0.64 %). Validación débil: de 248 tramos `posible_obra_nueva`
  (cambio_sentinel2) solo 1.2 % (z=3) a 23 % (z=2) caen en la zona; los 13,871 polígonos "via_no_visible" del motor v4 casi no
  cambian en S2 2017→2025 (puntaje mediano 1.3 vs 1.5 global), es decir, son sobre todo obra 2010-2017 o artefactos de registro.
- No hay referencia independiente: no se afirma precisión. Las cifras son cotas de orden de magnitud, no la expansión real.
- Los m2 son estimados con intervalo y nunca se suman a "medido".

## Siguiente paso
Landsat 5 (2010) por un camino accesible (p. ej. permitir el host de MPC o descarga puntual) o AEF/embeddings (`data/recientes/aef`,
2017-2021) para cerrar 2010-2017; calibrar el umbral con una referencia independiente (p. ej. fraccionamientos con fecha de entrega).
