# PMDUH 2023 (IMPLAN) y material del pavimento: indicios de concreto (2026-12-03)

Fuente: IMPLAN Hermosillo, PMDUH 2023 (48.9 MB, 506 pp.), plano `07_PMDU_EP_05a_VIALIDADES_HILLO.pdf` y Programa de Drenaje
Pluvial e Infraestructura Verde 2018 (documentos públicos municipales; uso educativo con atribución). Descargas en `data/pmduh/` (fuera de git).
Código: `platinus/material_indicios.py`, `scripts/material_indicios.py`, `tests/test_material_indicios.py`.
Salidas: `docs/evaluacion/material_indicios.csv` (por vía) y `material_indicios_tramos.csv` (pendiente por tramo de 50 m).
**No cambia los m² del motor** (norma de diseño, no medición; AGENTS.md #2/#3). Propiedad opcional `vialidades[*].material_indicios`
(`PLATINUS_MATERIAL_INDICIOS=1`, apagada por omisión).

## 1. Lista de "calles canal": NO existe en los documentos
- PMDUH §10.4.1.3 num. 20 solo da la **regla**: calles canal → concreto hidráulico; también pendiente < 4 al millar o > 6 %.
  `pdftotext` sobre las 506 páginas: una sola mención normativa, ninguna enumeración de calles.
- Drenaje 2018 (255 pp.): "Calle Canal" es el nivel 6 de la jerarquía de conductos, sin lista nominal (los conductos listados son
  canales/colectores/cajones, no calles). Las calles canal, si se mapean, están en planos raster.
- Resultado: `m2_pmduh_canal = 0` en las 52 vías; **no se infiere** qué calles son canal. `data/pmduh/calles_canal.csv` (columna `via`) queda
  como punto de entrada si aparece una lista digital.

## 2. Jerarquía vial del plano: omitida (no automatizable de forma fiable)
- El PDF dice "Esri ArcMap / Ghostscript", pero **no es vectorial**: `get_drawings` devuelve 231 trazos (897 segmentos) que son solo
  leyenda, marco y retícula; la red vial son 187 bandas JPEG de 3911×17 px (~14 m/px a 1:80 000).
- Georreferenciar sería posible (LCC EPSG:6372 con retícula rotulada), pero clasificar color de línea a 14 m/px mezclaría calles
  contiguas y no daría tramos por vía. Además la jerarquía no determina material. Omitido; sin cifras.

## 3. Pendiente (MDT INEGI 1.5 m) como indicio
Método: por tramo de 50 m de cada way del corredor, ajuste lineal de la cota (mediana transversal ±4 m, cada 5 m) en ventana de 200 m;
error estándar (EE) del ajuste. `lt4` = |s| < 4 ‰; `lt4_resoluble` = |s| + 1.96·EE < 4 ‰; `gt6` = |s| > 6 %.
Advertencia: el EE usa residuos independientes (optimista: el error del MDT está autocorrelacionado); el MDT tiene ruido vertical
de metros. Tomar `lt4_resoluble` como cota superior del indicio, no como medición.

Cifras reales (v7, 52 vías, m² del motor asignados a tramos sin doble conteo: 4 348 140 de 4 348 487; MDT evaluable 3 515 636 m²):

| Fuente de indicio | m² |
|---|---|
| OSM `surface=concrete*` | 329 259 |
| PMDUH calle canal | 0 (sin lista) |
| Pendiente < 4 ‰ (nominal) | 1 343 162 (30.9 %) |
| Pendiente < 4 ‰ resoluble | 1 128 456 |
| Pendiente > 6 % | 7 915 |
| Unión de indicios | 1 454 054 (33.4 %) |

Discrepancias (solo tramos con MDT): OSM concreto sin pendiente < 4 ‰ ni > 6 %: 95 073 m²; OSM asfalto con pendiente de concreto: 380 457 m².
EE mediano 0.3 ‰, p90 0.82 ‰.

Chequeo de coherencia (tramos): |pendiente| mediana 2.8 ‰ en tramos OSM concreto (n=548; 66 % < 4 ‰) frente a 5.9 ‰ en OSM asfalto
(n=2029; 35 %) y 5.0 ‰ en sin etiqueta (n=4079; 41 %). Hay asociación débil entre la norma y el etiquetado OSM, pero 35 % de los tramos
asfaltados caen < 4 ‰: **la pendiente no distingue material** (la norma es para obra nueva y Hermosillo es muy plana).

Por vía (m² OSM concreto / pendiente < 4 ‰): Colosio 200 401 / 162 030; Camino del Seri 71 629 / 116 415; Reforma 24 499 / 29 929;
Quiroga 19 988 / 109 852; Kino 9 982 / 0. En Colosio la etiqueta OSM contradice la licitación de recarpeteo asfáltico
(`colosio-licitacion.md`) y su pendiente baja no es prueba de concreto.

## Conclusión
El PMDUH no aporta una capa de calles canal; la pendiente da un indicio débil y no resoluble de forma fiable con el MDT. El material
sigue siendo "dudoso" donde OSM etiqueta concreto o la pendiente < 4 ‰ (≈ 1.45 M m² de 4.35 M); la reducción real solo vendrá de imagen
reciente de mayor resolución o datos de obra (licitaciones). Los m² del motor no se tocan.
