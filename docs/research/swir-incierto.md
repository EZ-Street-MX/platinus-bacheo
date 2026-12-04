# SWIR (Sentinel-2 B11/B12) contra el incierto saturado de v8 (2026-12-04)

Hipótesis: en el desierto de Sonora el asfalto y el suelo desnudo/caliche se separan en el infrarrojo de onda corta
aunque el RGB 1 m de INEGI 2010 no los distinga (incierto-51-causa1.md). Objetivo: `fallo_algoritmo |
cota_saturada:asfalto_mas_alla_de_ext` (305 k m² en v8). **Prueba fijada antes de ver resultados.**

## Diseño fijado (pre-registro)
- Insumos: compuestos medianos S2 L2A 20 m (B02, B04, B8A, B11, B12; máscara SCL; nubes < 10 %, ≤ 6 escenas/tile),
  `2017_18` (mar-2017 a jun-2018) y `2025` (mar-jun 2025). Script `scripts/s2_swir_compuesto.py`; rejilla de `s2_2025.tif`.
- Rasgos por píxel y compuesto: NDBI=(B11−B8A)/(B11+B8A), BSI=((B11+B04)−(B8A+B02))/(…+…), B11/B12, B12.
- Firmas (sin tocar evaluación): asfalto = `medido` v8 erosionado 5 m; suelo = `rechazado` v8 (los «huellas de terreno» se
  entienden como esa misma capa: es la única de terreno en los JSON). Solo píxeles de 20 m con ≥ 90 % de su área en la clase
  (rejilla de 4 m); un trozo < 20 m de ancho no produce píxeles puros y queda fuera.
- Clasificador: regresión logística (4 rasgos estandarizados, pesos de clase balanceados, umbral p ≥ 0.5, sin ajustar) por
  compuesto. Regla «suelo» = ambos compuestos dicen suelo (AND). Discriminación interna con validación cruzada por vía.
- Validación independiente (no entra en las firmas): (a) ventana OAM 2020 (`ref_oam_independiente.geojson`:
  `calzada_segura` = asfalto, `no_calzada` = no asfalto; `dudosa` fuera; píxeles puros ≥ 90 %); (b) muestra visual
  `excesos_borde.csv` (franjas tope→semiancho v8; `bocacalle` = asfalto real). Métrica: precisión y recall de «suelo» con IC95 Wilson.
- Decisión fijada: precisión de suelo ≥ 85 % en la validación (límite inferior del IC no se exige, pero se reporta; si n es
  insuficiente para decidir se declara indeterminado y NO se implementa) → implementar v10x (experimental, bandera
  `PLATINUS_SWIR` apagada): incierto saturado con firma SWIR de suelo → `rechazado:sin_calzada_visible`, nunca a medido.
  Si no, resultado negativo.

## Resultados
Compuestos: 2017_18 y 2025 (`data/imagenes/s2_swir_*.tif`, ver `.json` para escenas). Script: `scripts/swir_incierto.py`.

**Prueba fijada (píxeles puros ≥ 90 %): INDETERMINADA.** A 20 m casi ningún píxel cae entero en una clase: asfalto
(núcleo −5 m) 21 px, suelo (`rechazado`) **1 px**, incierto saturado 9 px (de 649 k, 107 k y 302 k m²). Las franjas
saturadas y los rechazados son angostos; el clasificador no se puede entrenar (1 px de suelo) ni validar. Por la regla
fijada («n insuficiente → no implementar») **no se implementó v10x ni `PLATINUS_SWIR`**.

**Exploratorio (pureza ≥ 50 %, desviación declarada del diseño; no decide nada):** asfalto 406 px, suelo 64, saturado 178.
| Prueba | Precisión suelo | Recall suelo |
|---|---|---|
| Firmas, CV por vía, 2017_18 | 70.9 % (IC95 60–80) | 87.5 % |
| Firmas, CV por vía, 2025 | 53.5 % (IC95 44–63) | 82.8 % |
| Firmas, CV por vía, AND | 82.5 % (IC95 71–90; 52/63) | 81.2 % (IC95 70–89) |
| OAM 2020, AND (460/462 vs 535 no-asfalto, 18 asfalto) | 99.6 % (no informativa) | 86.0 % |
| Muestra visual (bocacalle 5 px, frontal 7, camellón 3, obra 6) | 0–2 de 5–7 marcados suelo | — |
Lectura: (1) la precisión de firmas AND (82.5 %) queda bajo el 85 % fijado y sus firmas «suelo» son rechazados
mayormente vegetados (firma verde ≥ 90 %), no caliche, así que el SWIR puede estar separando vegetación; (2) la
precisión OAM es artefacto de prevalencia (97 % de los píxeles puros OAM son no-asfalto; solo 18 de asfalto); (3) la muestra
visual no tiene una clase «suelo desnudo» (son excesos de borde) y sus franjas casi no dan píxeles de 20 m;
(4) el 62 % (AND; 2025 solo 86 %, 2017_18 63 %) de 71 k m² de saturado puro sería «suelo»: los dos compuestos discrepan,
no hay coherencia temporal. Sin una referencia independiente de suelo desnudo con anchura ≥ 20 m no se puede decidir.

**Conclusión:** resultado negativo/indeterminado. S2 a 20 m no resuelve trozos de pocos metros de ancho (la causa
n.º 1 son franjas junto a la calzada). Seguirían siendo incierto. Para reabrir hace falta una referencia de suelo
desnudo (≥ 20 m) independiente; no se ajustaron umbrales.
