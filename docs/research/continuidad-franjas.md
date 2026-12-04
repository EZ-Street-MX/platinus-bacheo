# Continuidad de calzada: franjas transversales inciertas (v10x)

Fecha 2026-12-04. Motor: `platinus/continuidad.py` (bandera `PLATINUS_CONTINUIDAD`, apagada por omisión; resultados en
`data/resultados/v10x`, fuera de git; v8 intacto). Sin validación de campo: **no** afirma error ni precisión.

## 1. Diagnóstico (51 vías v8, `incierto_causas_m2` + geometrías)
Las franjas rectangulares que cortan la calzada **no son el «corte de interpolación»** (`interrupcion_artificial`), sino la
**cota saturada** (`contexto._extender_cota` / `tiras_sat`): el asfalto visible llega a la cota OSM (semiancho + margen) en
estaciones consecutivas del transecto (cada 2 m) y toda la tira (eje → cota, un lado o ambos) pasa a `fallo_algoritmo`.
Evidencia (m² de incierto v8, 51 vías): `cota_saturada:asfalto_mas_alla_de_ext` 304,888; `cota_saturada:supera_techo_via`
175,246 (ambos = 480 k de los ~573 k de `fallo_algoritmo`); `interrupcion_artificial:*` solo 134 k en 12.7 k trozos pequeños
(mediana 5 m², p90 ≈ 20–27 m²: ruido de borde, no franjas). Los trozos `cota_saturada` miden mediana 2.2 × 9 m (tira de 2 m
por el semiancho). En calle Yáñez y Monteverde el trazado de v8 muestra rectángulos de lado a lado (o del borde al eje) entre
tramos verdes. Del área que la regla rescata (21,956 m²), **98 %** viene de `cota_saturada` (12,122 `supera_techo_via`,
8,659 `asfalto_mas_alla_de_ext`) y solo 1,175 m² de `interrupcion_artificial` (655 salto_de_ancho, 322 tramo_largo, 198
cruce_o_exclusion). Por qué ocupa el ancho completo: la tira se construye hasta la cota en ambos lados a la vez.

## 2. Regla (aislada, `continuidad.aplicar`, aplicada al final de `reconstruir`)
Candidatos: trozos incierto con causa `fallo_algoritmo` (no `error_geometrico`, `sombra`, `limite_fisico_mds`). Por calzada
(identidad por `zonas_via`; si el trozo cae en dos calzadas → no), estaciones cada 2 m; franja = estaciones consecutivas con
candidato (se unen las separadas por ≤ 4 m medidos). Se rellena solo si TODO se cumple:
1. Largo de la franja ≤ `CONT_LARGO_MAX_M` = 40 m.
2. Vecinos medidos (directo+inferido, mediana de ≥ 2 estaciones en 6 m) a ambos lados, no saturados (< cota − 0.1 m).
3. Semiancho izq. y der. antes/después difieren ≤ `CONT_DIF_ANCHO_M` = 1.5 m (≈ 1.5 × `TOLERANCIA_ANCHO_M`).
4. Sin nodo de intersección/enlace (`topologia`) a ≤ cota + 4 m de la franja; sin otra vía OSM ni otra calzada objetivo en el puente.
5. Sin **camellón**: pieza de no-pavimento que toca el puente, alargada (largo/ancho ≥ 4), paralela (≤ 25°) y de ≥ 30 m. Un
   no-pavimento compacto > 15 m² dentro del puente (concreto) también bloquea; manchas ≤ 15 m² (sombra, árbol, vehículo,
   ruido) no bloquean y se descuentan del puente.
Resultado: `inferido_continuidad` = puente (interpolación lineal del semiancho izq./der. entre vecinos, nunca más ancho que
el mayor) ∩ trozo incierto. El exceso fuera del puente sigue incierto. Umbrales = heurística no calibrada.
Pruebas: `tests/test_continuidad.py` (13: relleno, interpolación, ancho distinto, largo, cruce, otra vía, mancha, camellón,
concreto, sin vecino, causa distinta, unión de franjas, bandera apagada).

## 3. Resultados 51 vías (v10x vs v8, `scripts/comparar_continuidad.py`, `total_continuidad.py`)
- Incierto → inferido (suma por vía): **22,267 m²** (incierto 1,090,970 → 1,068,703, −2.0 %; inferido 34,591 → 56,702). Medido igual.
- Unión sin doble conteo: medido+inferido 4,220,486 → 4,241,991 (+21,505, +0.5 %); incierto 1,074,605 → 1,052,947 (−21,658).
  Rango oficial v8–v5 (4.22–5.39 M): el límite inferior sube ≈ 0.5 %; el superior (v5) no se recalculó.
- Mayores: Paseo Río Sonora Norte 1,853; Quiroga 1,689; Francisco Serna 1,460; Río Sonora Sur 1,197; Lázaro Cárdenas 1,125;
  Luis Orci 1,051; Colosio 879. Residenciales: Yáñez 537, Monteverde 589, Navarrete 390, General Piña 209, Gándara 253, Rosales 202.
- 790 franjas rellenadas. Es una ganancia pequeña: la mayor parte del `fallo_algoritmo` no es «franja corta entre medidos».

## 4. Dónde NO aplica (m² de candidatos `fallo_algoritmo`, total 51 vías)
| Resultado | m² | % |
|---|---|---|
| largo (> 40 m seguidos) | 398,336 | 57.0 |
| vecino saturado (el vecino también toca la cota) | 97,235 | 13.9 |
| calzadas solapadas (identidad ambigua) | 70,406 | 10.1 |
| ancho distinto (> 1.5 m) | 62,948 | 9.0 |
| **ok (rellenado)** | 23,726 | 3.4 |
| sin vecino medido (< 2 estaciones o extremo de vía) | 18,616 | 2.7 |
| cruce / nodo | 15,318 | 2.2 |
| otra vía OSM | 12,087 | 1.7 |
| camellón / concreto | 473 / 235 | 0.1 |
Casos: (a) tramos `largo` son asfalto ancho continuo que supera la cota OSM (OSM subestima el ancho): no es una «franja», es
saturación real y sigue incierta. (b) `vecino_saturado`: los vecinos tampoco tienen borde real, no hay qué interpolar.
(c) Yáñez (-110.95790, 29.08912): franja con semiancho 4.8/4.0 m antes y 5.9/6.0 m después → `ancho_distinto` (6.0 vs 4.0 en el
lado der. = 2.0 m > 1.5), no se rellena aunque la calle claramente continúa: umbral conservador, no calibrado. (d) Monteverde
(vía con cota 11.6 m y vecinos a 10–11.7 m): la mayoría `vecino_saturado`/`largo`.
Limitación: el relleno es asfalto **visible** reclasificado (estaba saturado), no una medición nueva; el MDS no se usa para
detectar camellones (solo forma sobre la capa `nopavimento`); un camellón partido en tramos < 30 m no se detecta.

## 5. Verificación visual (ortofoto INEGI 2010, no Google; PNG en scratchpad de la sesión)
`scripts/overlay_continuidad.py` (rojo = incierto v8, cian = nuevo inferido). Calle Yáñez (-110.95798, 29.09075): 5 rectángulos
cian sobre la calzada oscura entre tramos medidos, bordes coherentes. Calle General Reyes (-110.96985, 29.15442): puente de ~190 m²
sobre la calzada entre dos tramos medidos. Un solo observador, sin referencia independiente.

## Reproducir
`PLATINUS_CONTINUIDAD=1 python scripts/remedir_51.py --motor v10x` (~1 h; un worker puede superar 6 GB: no más de 2 en paralelo).

## Iteración 2 (v10x2, 2026-12-04): por lado, ancho menor, cadenas saturadas, borde de imagen
Cambios en `continuidad.py` (19 pruebas): (1) evaluación POR LADO; (2) semianchos vecinos con dif. 1.5–4 m (`CONT_DIF_ANCHO_MAX_M`)
→ puente con el semiancho MENOR (el sobrante sigue incierto), > 4 m no; (3) vecino saturado (medido ≥ cota − 0.1) se suma a la
franja como cadena: se rellena solo si la longitud TOTAL sin vecino medido ≤ 40 m; lo rellenado nunca es vecino; (4) estaciones
con borde de imagen fiable (`bordes`, estado 0) cortan la franja y son vecino (un tramo > 40 m se recorta ahí; sin borde fiable
sigue incierto). Camellón, cruce, otra vía, concreto y manchas igual que antes.
Resultados 51 vías (suma por vía; v8 → v10x2): incierto 1,090,970 → 994,310 (−96,660, −8.9 %); inferido 34,591 → 131,810
(+97,219; v10x: +22,111); medido −167 (efecto colateral de la recuperación multitemporal, 0.004 %). Unión sin doble conteo:
medido+inferido 4,220,486 → 4,316,183 (+95,697, +2.3 %); incierto 1,074,605 → 979,273. 51/51 vías con ganancia.
Top 10 (m² a inferido): Quiroga 8,940; Lázaro Cárdenas 7,299; Camino del Seri 5,961; Mazatán 4,682; Colosio 4,668; Luis Encinas
4,273; Río Sonora Norte 4,193; Solidaridad 3,629; Francisco Serna 3,317; Progreso 3,187. Calle Yáñez 545 → 1,037.
Origen: `supera_techo_via` 44,450; `asfalto_mas_alla_de_ext` 37,820; `interrupcion_artificial` 9,493 (resto de `fallo_algoritmo`).
Por modo: 14,589 m² con ancho menor, 3,814 m² por cadena saturada.
Distribución «no aplica» (m² candidatos por lado, 50 de 51 corridas con registro): largo > 40 m sin borde 49 %; calzadas solapadas
11 %; sin vecino medido 10 %; cruce 6 %; otra vía 5 %; ancho > 4 m 2 %; camellón/concreto 0.1 %; rellenado 17 %.
Verificación visual (INEGI 2010, PNG en el scratchpad): Yáñez (-110.95790, 29.08912) ahora se rellena (franja cian sobre la calzada;
quedan astillas rojas de borde, otra causa). Avenida Mazatán (-110.96654, 29.13456): rectángulos cian transversales entre tramos
medidos, **pero algunos sobresalen de la calzada visible hacia los lotes**: el puente hereda el semiancho de los vecinos medidos v8
(8–10 m), por lo que cualquier exceso de v8 en los vecinos se copia a la franja. Riesgo de sobre-relleno, sin referencia independiente.

## Iteración 3 (v10x3, 2026-12-04): derecho de vía = espacio entre manzanas MGN
`continuidad.aplicar(..., manzanas=)`: la unión de manzanas MGN 2020 contraída `CONT_MANZANA_MARGEN_M` = 0.5 m hacia la calle
(`limite_manzana.interior_manzanas`) (a) se resta de la geometría medida antes de medir los semianchos vecinos (base = semiancho
recortado por manzana) y (b) se resta de cada puente: nunca entra en una manzana. Sin datos MGN la regla sigue igual y lo
rellenado se cuenta aparte (`ok_sin_manzana`; en las 51 vías fue 0: siempre hubo manzanas). 22 pruebas.
Resultados 51 vías (suma por vía; v8 → v10x3): incierto 1,090,970 → 1,013,674 (−77,296); inferido +77,583 (v10x2 +97,219,
v10x +22,111); medido −161. Unión sin doble conteo: medido+inferido 4,220,486 → 4,296,579 (+76,093, +1.8 %); incierto 998,590.
Top 10 (m²): Quiroga 7,954; Lázaro Cárdenas 5,686; Camino del Seri 4,786; Colosio 3,814; Luis Encinas 3,644; Río Sonora Norte
3,604; Solidaridad 3,159; Río Sonora Sur 3,004; Progreso 2,936; Mazatán 2,862 (v10x2: 4,682). El recorte quita 19,636 m² a v10x2.
Verificación visual (INEGI 2010): en Mazatán (-110.96654, 29.13456) **dos rectángulos centrales siguen sobresaliendo de la
calzada visible**: el borde de manzana MGN 2020 queda más lejos que la calzada de 2010 (frontales/aceras/banqueta de por medio),
así que la manzana solo corta lo que ya es lote. El sobre-relleno se reduce, no desaparece. Yáñez (-110.95790, 29.08912) sigue rellenándose
dentro de la calzada (670 m² en la ventana de la vía).

## Iteración 4 (v10x4, 2026-12-04): tope por mediana del semiancho medido (±150 m)
Semiancho del puente = min(vecino menor / interpolado, MEDIANA del semiancho medido de ese lado en ±`CONT_MEDIANA_VENTANA_M` = 150 m
de la misma calzada, sin estaciones saturadas ni inciertas); con < `CONT_MEDIDO_MIN_M` = 20 m medidos en esa ventana no se rellena
(`sin_medido_ventana`). Se mantiene el recorte por manzana. 24 pruebas. Arreglo colateral: `diagnostico.particionar` usa rejilla de
1 mm si `difference` lanza TopologyException (apareció en Calle Gustavo Muñoz con las nuevas geometrías).
51 vías (suma por vía): inferido +69,450 m² (v10x3 +77,583; v10x2 +97,219; v10x +22,111); incierto 1,090,970 → 1,021,487; medido −132.
Unión sin doble conteo: medido+inferido 4,288,687 (+68,201 vs v8); incierto 1,006,177. El tope por mediana limita 49,499 m² y
5,733 m² no se rellenan por poca ventana medida. Top 10 (m²): Quiroga 5,712; Lázaro Cárdenas 4,648; Camino del Seri 4,309; Colosio 3,600;
Luis Encinas 3,534; Río Sonora Norte 3,092; Solidaridad 2,962; Mazatán 2,858; García Morales 2,747; Río Sonora Sur 2,685.
**Mazatán no cambia (2,862 → 2,858)**: la mediana medida de v8 en esa avenida ya es 9.5 m (izq.) y 7–8 m (der.), ~17 m totales, el doble de la
calzada visible en la ortofoto; los rectángulos cian del PNG siguen igual. El exceso viene del propio «medido» v8 (asfalto
frontal/lotes), no del puente: ninguna regla basada en el medido vecino puede corregirlo; requiere atacar el medido (borde, frontales).
