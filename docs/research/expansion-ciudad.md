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

## Extensión 2010→2017 (Landsat 5 → Landsat 8, 30 m)
`scripts/landsat_compuestos.py` (Planetary Computer, SAS gratuito; 8 escenas mar-jun cada una, máscara QA_PIXEL) y
`scripts/expansion_ciudad.py --periodo 2010_2017` (misma metodología y z=3; ventana 150 m = 5 px, 2 ha = 22 px; máscara a 10 m).
El ancho S2 de los tramos se mide sobre el compuesto S2 2017. Salidas: `data/resultados/reciente_ciudad_2010_2017/`,
`docs/evaluacion/expansion_ciudad_2010_2017{.csv,_resumen.json}`. Reportado por separado de 2017→2025.

| | 2010→2017 | 2017→2025 |
|---|---|---|
| Zona (z=3) | 24.4 km2 | 9.8 km2 |
| km OSM en zona (% de 3,640 km) | 108.3 km (2.98 %) | 23.3 km (0.64 %) |
| km sin evidencia de calzada en S2 | 79.6 | 16.5 |
| m2 estimados mín – est – máx | 104,913 – 179,011 – 331,530 | 32,960 – 53,398 – 85,492 |
| Sensibilidad z=2.5 / z=2.0 (km, %) | 182 (5.0 %) / 298 (8.2 %) | 56 (1.5 %) / 184 (5.1 %) |

Acumulado z=3: ~131 km (3.6 %) de red OSM posterior al vuelo INEGI 2010 (zonas casi sin traslape; sumar con cautela).
Validación débil: `posible_obra_nueva` (cambio_sentinel2, 2017→2025) cae 10.9 % en la zona 2010→2017 y `sin_cambio` 1.4 %.
**Efecto sobre el motor v7** (ortofoto 2010; 51 vías, polígonos incierto/rechazado): solo 2.7 % de los de causa `fallo_algoritmo`
(29 mil de 759 mil m2) y <2 % de las demás causas caen en la zona 2010→2017: en esas 51 vías el incierto NO se explica sobre todo
por obra posterior a 2010 detectable con esta heurística. La zona afecta sobre todo a la periferia fuera de las 51 vías.

## Limitaciones (importantes)
- (Superado por la extensión) Con solo S2, el "antes" era 2017. La textura de la ortofoto INEGI 1 m como "antes" 2010 se probó y
  no separa tramos nuevos de viejos (umbral 14: 41 % vs 43 %); descartada.
- **Muy sensible al umbral y sin verdad terreno**: z=2.0 → 49.5 km2 de zona, 184 km (5.1 %), 0.51–1.21 M m2; z=2.5 → 22 km2,
  56 km (1.5 %), 0.11–0.27 M m2; z=3.0 → 9.8 km2, 23 km (0.64 %). Validación débil: de 248 tramos `posible_obra_nueva`
  (cambio_sentinel2) solo 1.2 % (z=3) a 23 % (z=2) caen en la zona; los 13,871 polígonos "via_no_visible" del motor v4 casi no
  cambian en S2 2017→2025 (puntaje mediano 1.3 vs 1.5 global), es decir, son sobre todo obra 2010-2017 o artefactos de registro.
- No hay referencia independiente: no se afirma precisión. Las cifras son cotas de orden de magnitud, no la expansión real.
- Los m2 son estimados con intervalo y nunca se suman a "medido".

## Siguiente paso
Landsat 5 (2010) por un camino accesible (p. ej. permitir el host de MPC o descarga puntual) o AEF/embeddings (`data/recientes/aef`,
2017-2021) para cerrar 2010-2017; calibrar el umbral con una referencia independiente (p. ej. fraccionamientos con fecha de entrega).
