# Referencia de calzada independiente del clásico en la huella OAM (2026-12-03)

Problema: la referencia OAM del banco (`oam_2020_clasico`) usa el MISMO segmentador clásico (~40 % es suelo): sin positivos
independientes. Aquí se construye otra, con dos métodos que no usan color/Otsu de `platinus.segmentacion`, y se evalúan los motores.
Código: `scripts/ref_oam_independiente.py` (construcción), `scripts/eval_ref_oam.py` (evaluación vía `banco_comun --ref-geojson`;
`ref_geojson` ahora acepta `calzada_segura`=positivo, `no_calzada`=negativo, `dudosa`=excluida). Tests: `tests/test_ref_oam_independiente.py`
(sintéticos, no miden precisión). Resultados: `docs/evaluacion/banco/resultados_ref_oam_independiente.csv`; referencia:
`docs/evaluacion/banco/ref_oam_independiente.geojson` (4326, 0.5 MB).

## Método (OAM 2020-01-17, 6.5 cm, CC-BY, tirogue; remuestreado a 0.30 m, 0.32 km², toda la huella)
- **A** UperNet-Swin OpenEarthMap (`kishan4444/...`, clase 3 road; pesos sin licencia declarada, datos OEM CC-BY-NC-SA: uso educativo NC
  con atribución), ventana 640 px con solape 64. Marca 19 202 m² como vía. Distingue bien calzada de banqueta/estacionamiento
  (clase `developed_space`) en la inspección visual; incluye algunos caminos de terracería del cerro (no se separa pavimento de tierra).
- **B** SAM2.1-tiny (Apache-2.0): caja ±13.5 m + punto positivo cada 12 m sobre el eje OSM, 6 negativos en las huellas de edificios OSM
  más cercanas; máscara de mayor IoU predicho (≥0.5, ≥150 m², <85 % de la caja). Marca 45 246 m²: **se filtra a banquetas/bordillo/
  lotes contiguos** (la caja es ancha), por eso solo no basta. Intentos descartados: punto único sin caja (máscaras de carriles/autos,
  1.2 k m² total) y puntos con tope de área 2 500 m² (idem).
- Fusión: **calzada_segura = A∩B** (16 579 m²), **dudosa = A xor B** (29 598 m²), resto válido **no_calzada** (212 202 m²); manchas <6 m² se
  descartan. IoU A–B = 0.35 (A⊂B en 87 %).

## Independencia
Comparte con el motor: solo el eje OSM (prompt de B) y las huellas OSM (negativos de B). NO comparte: segmentador, umbrales ni calibración
de color. Pero: (1) A y B son modelos preentrenados sin verificación en Hermosillo; (2) la imagen es la misma que usa el motor "unificada"
en esta ventana (OAM); (3) el eje OSM acota B, y B recorta lo que A vería lejos del eje. **No es verdad de campo**.

## Resultados (n = 1 ventana; sin IC; cifras reales de `resultados_ref_oam_independiente.csv`)
Referencia **estricta** (dudosa excluida; positivos = segura) y **liberal** (dudosa = calzada). La verdad plausible está entre ambas.
| Motor / nivel | ref | pos_ref m² | pred m² | IoU | precisión | recall | error sup. | borde m |
|---|---|---|---|---|---|---|---|---|
| clásico anterior (sin corrección bimodal), segmentador INEGI 2010, corredor 18 m | estricta | 9 128 | 58 859 | 0.206 | 0.206 | 0.998 | +384 % | 4.1 |
| idem | liberal | 23 729 | 58 859 | 0.404 | 0.404 | 0.996 | +146 % | 4.8 |
| v3 = v4 (segmentador), corredor 18 m | estricta | 9 128 | 30 447 | 0.213 | 0.244 | 0.624 | +155 % | 5.3 |
| idem | liberal | 23 729 | 30 447 | 0.308 | 0.420 | 0.536 | +27 % | 3.5 |
| unificada anterior, imagen OAM, recortada a 12 m del corredor medido | estricta | 3 786 | 4 586 | 0.870 | 0.924 | 0.937 | +1.5 % | 0.9 |
| idem | liberal | 6 184 | 4 586 | 0.659 | 0.941 | 0.687 | -27.0 % | 2.7 |
| unificada v3 = v4 | estricta | 3 784 | 4 457 | 0.859 | 0.928 | 0.920 | -0.9 % | 1.1 |
| idem | liberal | 6 017 | 4 457 | 0.664 | 0.946 | 0.690 | -27.1 % | 2.5 |
- v3 y v4 **coinciden exactamente** (v4 solo cambia `contexto.py`; aquí no hay tramo largo ocluido; el segmentador es el mismo).
- En ámbito ventana completa (400 m, sin recortar al corredor) el segmentador INEGI sobredetecta aún más (IoU 0.07 / 0.13 con ref estricta/liberal
  para anterior-v3: FP 131 k / 76 k m²), coherente con el 55 % de la ventana marcada como asfalto ya documentado.
- "Unificada" mide la **imagen OAM 2020 de 6.5 cm** (donde hay bordillos, marcas y sombras visibles), no INEGI 2010: su acuerdo alto con la
  referencia estricta es esperable parcialmente (misma imagen, referencia recortada a su corredor: sesgo favorable) y la ref liberal indica
  que puede subestimar hasta ~27 % si las zonas dudosas fueran calzada. El rango [-27 %, +1.5 %] es la incertidumbre honesta, no un error < 5 %.
- Lectura: con una referencia no clásica, el clásico sobre INEGI 1 m **sobredetecta** (precisión 0.2–0.4 en corredor) y la corrección bimodal
  lo mejora (pred 58.9 k → 30.4 k m²) pero a costa de recall (0.998 → 0.62 estricta). Sobre 6.5 cm el motor completo queda entre ambas referencias.

## Límites
- n = 1 ventana (0.32 km² de toda la ciudad, un cerro con calles de terracería y una vía principal): sin IC; no extrapolar.
- 2020 vs 2010: el motor INEGI se compara con una imagen 10 años posterior; las discrepancias mezclan error del motor y cambios reales.
- Referencia sin verificación de campo ni de un humano; A y B pueden coincidir en errores (sombras, pavimento viejo claro, terracería = "road").
- "Segura" subestima la calzada (B se limita al eje OSM y a máscaras de IoU≥0.5); "dudosa" incluye bordillos/banquetas que B desborda.
- <5 % no se afirma: falta referencia con medición real (licitaciones, #117).

### Comparación del panel con superficie común (#153)

`python -m scripts.eval_ref_oam --solo-unificada --salida docs/evaluacion/banco/resultados_ref_oam_independiente.csv`
usa los JSON guardados de v4, v5 y v6, o los indicados con `--uni`.
La referencia estricta y liberal se rasteriza en las mismas ventanas fijas
para todos los motores. Se conservan las filas históricas y se actualizan
las filas de ventana común si existen. Un motor que omite asfalto no
reduce la referencia con su propia huella.

Los valores previos de recall 0.92 y 0.78 usaron recortes por motor. Su
diferencia no permite atribuir una pérdida a v5. Hay que comparar conteos
de verdaderos positivos y omisiones con la misma referencia (ver abajo).

### Resultados en ventana común, INEGI 2010 (2026-12-03, #153)
JSON de "Periférico Sur" con `platinus.unificada --congelado` (ortofoto INEGI 1 m 2010; OAM solo en la referencia), en `data/resultados/<motor>/`:
v7 = por omisión; v6 = `PLATINUS_MDS_LIMITE=0`; v5 = además `PLATINUS_BORDE=` (vacío); v4 = código en `970ee9a^` (sin rechazo de terreno
ni tramo largo; sin `--congelado`, con `PLATINUS_AUTO_INEGI=0`, misma calibración local). Ventana OAM 400x400 m, n=1, sin IC.
| motor | ref | pos_ref m² | pred m² | err. sup. | IoU | prec. | recall | FP m² | FN m² |
|---|---|---|---|---|---|---|---|---|---|
| v4 = v5 | estricta | 9 128 | 5 084 | -60.4 % | 0.300 | 0.815 | 0.322 | 669 | 6 185 |
| v6 | estricta | 9 128 | 4 324 | -65.4 % | 0.291 | 0.878 | 0.304 | 384 | 6 357 |
| v7 | estricta | 9 128 | 4 312 | -65.5 % | 0.290 | 0.878 | 0.303 | 384 | 6 366 |
| v4 = v5 / v6 / v7 | liberal | 24 071 | 5 084 / 4 324 / 4 312 | -79 / -82 / -82 % | 0.176 / 0.159 / 0.159 | 0.872 / 0.917 / 0.917 | 0.181 / 0.162 / 0.161 | 641 / 354 / 354 | 19 713 / 20 178 / 20 187 |
- v7 reproduce `mds-limite-fisico.md` (pred 4 324 -> 4 312 m², precisión 0.878): el recall difiere (0.304 vs 0.737) por la referencia común.
- **Discrepancia v4 0.92 vs v5 0.78**: no viene de v4 -> v5. Aquí v4 y v5 son idénticos (mismos m² por categoría) y el recall común es 0.32 en ambos.
  Esas cifras recortaban la referencia a la huella de cada motor (y 0.92 era "unificada anterior" sobre imagen OAM): recall alto = poca referencia dentro.
  Con referencia común, v5 -> v6 (borde) quita 285 m² de FP (669 -> 384) y 172 m² de TP (2 943 -> 2 771): ya no es "pérdida de recall" sino -5.8 % de TP.
- El recall común bajo (0.32) es de cobertura: la referencia incluye calles y terracería de la ventana que Periférico Sur no mide. No es error de v4-v7.
- No se reejecutó sobre imagen OAM: estas cifras no son comparables con las de la tabla anterior (que mezcla imagen OAM).
