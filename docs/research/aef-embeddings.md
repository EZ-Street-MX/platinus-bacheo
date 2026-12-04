# Embeddings AlphaEarth (Satellite Embedding V1) como indicador de asfalto/cambio — resultado mayormente negativo

Fecha: 2026-12-04 · Código: `scripts/aef_embeddings.py` · Salidas: `docs/evaluacion/aef_embeddings_{resumen.json,vias.csv}`;
rásteres (fuera de git) `data/resultados/aef/{prob_asfalto_2018,prob_asfalto_2024,coseno_2018_2024}.tif`; caché `data/aef/*.npy`.
**No es medición de m²**: los píxeles de 10 m no resuelven bordes de calzada; solo indicador de cobertura/cambio.

## Fuente y acceso (sin cuenta de Earth Engine)
- Copia COG pública en Source Cooperative: `s3://us-west-2.opendata.source.coop/tge-labs/aef/v1/annual/` (HTTPS
  `data.source.coop/tge-labs/aef/...`), años 2017–2025, 64 bandas int8 (A00–A63), 10 m, UTM por zona; índice
  `aef_index.parquet`. Copia **no soportada oficialmente por Google** (lo dice su README). Acceso permitido por el proxy.
- COG "bottom-up" (y positiva): se leen ventanas de filas desde el sur y se voltean. Verificado: R² de NDVI S2 2017 a partir
  de los 64 dims = 0.73 con la orientación usada vs 0.09 volteado. Descuantización `(v/127.5)² · signo(v)`.
- Recorte bbox (-111.08, 28.98, -110.88, 29.18) → rejilla 1948×2215 px (x0=492210, y1=3227930, EPSG:32612); 2 teselas por año
  (a ambos lados de -111°), solo bloques de 1024 px necesarios (~2×276 MB int8 en caché).

## Método
1. Etiquetas de la ortofoto INEGI 2010 (v8, 51 vías): **positivo** = píxel con ≥ 75 % cubierto por `medido`; **negativo** =
   píxel a ≤ 100 m del corredor v8, sin traslape con el corredor (+5 m) ni con ways OSM vehiculares (+8 m).
2. Solo píxeles **estables**: puntaje de cambio S2 2017→2025 < 2 y Landsat 2010→2017 < 2 (misma fórmula que
   `expansion-ciudad.md`) y fuera de ambas `zona_expansion`.
3. Logística (balanceada) sobre embeddings 2018; partición espacial por bloques de 1 km (48 de 163 bloques de prueba, semilla 0).
   Línea base: misma logística con 5 bandas + 4 índices del compuesto S2 2017.
4. Se aplica el mismo modelo a 2018 y 2024 (umbral 0.5); por vía: % de píxeles del corredor v8 (≥ 50 % de cobertura) que cambian.

## Resultados
| Bloques de prueba (4,426 pos / 58,019 neg) | Precisión | Recall | F1 | AUC |
|---|---|---|---|---|
| AEF 2018 (64 dims) | 0.496 | 0.939 | 0.649 | 0.976 |
| S2 2017 (9 rasgos) | 0.466 | 0.934 | 0.622 | 0.970 |

- **Cobertura**: los embeddings separan asfalto ancho vs. entorno casi igual que S2 crudo (+0.006 AUC, +0.03 F1). Precisión ~0.5:
  la mitad de los "asfalto" predichos están fuera de las máscaras (calles no etiquetadas, techos, estacionamientos).
- **Cambio 2018→2024 (negativo)**: mediana 18.2 % de píxeles del corredor cambia de clase (p90 40.7 %), pero en píxeles del
  corredor **estables según S2/Landsat** cambia el 22.9 % (fuera de corredores, 6.3 %). El "cambio" es ruido de píxeles mixtos
  en el borde/umbral, no obra: depende del tamaño de la vía (Spearman −0.43 con nº de píxeles) y es casi todo asfalto→no
  (18 vías > 22.9 %; Arreola, Gustavo F. Muñoz, Gándara, Mazatán ~45–52 %: calles céntricas estrechas, sin obra conocida).
  El modelo de 2018 **no transfiere** limpio a 2024 (mediana de fracción asfalto por vía 0.87 → 0.69).
- Concordancia con S2: Spearman por vía −0.55 entre % cambio AEF y % píxeles S2 z>3; a nivel píxel, AUC de (1−coseno
  2018·2024) para detectar S2 z>3 = 0.56, de |Δprob| = 0.41. Coseno mediano estable 0.901 vs zona de cambio 0.884.
- Único caso coherente: Vado del Río, no→asfalto 32 % (S2 z>3 en 24 %), pero solo 37 píxeles.

## Conclusión
Útiles como rasgo de **cobertura** a 10 m (equivalente a S2, sin ventaja práctica). **No sirven** para detectar asfalto/obra
reciente en las 51 vías: el cambio interanual está dominado por inestabilidad de los embeddings en píxeles mixtos y no concuerda
con S2. No se integran al motor. Posible uso futuro (no probado): comparar embeddings de áreas grandes (fraccionamientos nuevos),
donde S2 ya funciona.

## Atribución (CC-BY 4.0)
"The AlphaEarth Foundations Satellite Embedding dataset is produced by Google and Google DeepMind." Copia COG en
Source Cooperative (tge-labs/aef), consultada 2026-12-04. Etiquetas: ortofoto INEGI 1:10 000 (2010); OSM © colaboradores (ODbL);
Sentinel-2 (Copernicus) y Landsat (USGS) vía Planetary Computer.
