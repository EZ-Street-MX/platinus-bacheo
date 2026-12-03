# Estimado reciente para tramos no visibles en 2010 (2026-12-03)

Problema: `cambio_historico|via_no_visible_en_imagen` (v4: 311 958 m², 17 vías) y parte de `interrupcion_artificial:tramo_largo`
(173 366 m²) son vías que existen en OSM actual pero no en la ortofoto 2010. No se miden con 2010: se da **evidencia reciente con
intervalo**, aparte de "medido" y sin tocar el incierto original. Código: `platinus/vias_nuevas.py`, `scripts/vias_nuevas.py`.

## Método (por trozo de incierto asignado al tramo S2 de 50 m más cercano, Voronoi; resto sin tramo <= 60 m queda incierto)
1. Mapillary 2023+ (`mapillary/<slug>.geojson`, estación -> tramo): `ancho_m` completo (ambos sentidos) o un sentido.
2. Sentinel-2 2025: ancho por desmezcla NNLS "integral menos fondo" (compuesto `ahora`, 5 bandas; asfalto = 30 % más oscuro sobre ejes
   OSM, sin OAM), +-6 m (MAE del PoC `poc-sentinel2.md`, n=20, una sola vía; no es precisión demostrada). Calzada de un sentido = mitad
   (supone simetría; marcado en `metodo`). Función propia mínima (`AnchoS2`): no estaba `triple_colocacion.py` en la rama.
3. Cota superior: derecho de vía MGN 2020 entre manzanas (`hmo_26m.gpkg`, copiado a `data/recientes/vector/`).
4. `estimar()`: prioridad Mapillary > S2 > solo cota (ancho_m=None). `tramo_largo` solo entra con `posible_obra_nueva` en S2 o Mapillary.
Salida por trozo: {fuente, fecha, ancho_m, ancho_min_m, ancho_max_m, metodo}, m² min/est/max (tope = huella del incierto).
Capas: `data/resultados/reciente/<slug>.geojson`, `data/resultados/v4_reciente/<slug>.json`, `docs/evaluacion/vias_nuevas.csv`,
mapa `/api/mapa/reciente`. No se suma a medido. Fecha de aparición: solo la ventana S2 (2017 -> 2025) del tramo; **no** hice la serie anual.

## Cifras reales (v4, 51 vías; m² de incierto convertidos -> estimado reciente; mín / estimado / máx)
| origen | fuente | incierto (m²) | mín | estimado | máx |
|---|---|---|---|---|---|
| vía no visible | S2 desmezcla | 293 561 | 106 695 | 131 781 | 244 955 |
| vía no visible | Mapillary (un sentido) | 18 460 | 13 709 | 14 408 | 14 767 |
| tramo_largo | Mapillary | 30 519 | 21 954 | 22 206 | 22 449 |
| tramo_largo | S2 (obra nueva) | 7 214 | 4 183 | 4 260 | 6 440 |
| **Total** | | **349 754** de 485 258 afectados | **146 540** | **172 657** | **288 611** |

El estimado central es ~49 % del incierto convertido: la huella incierta de v4 sobrestima frente a la evidencia reciente.
Solo cota DdV: 0 m². Quedan 135 504 m² sin tramo S2/evidencia (vías sin capa S2, `tramo_largo` sin indicio).

## Límites
- Intervalo S2 muy ancho (máx/mín ~2.3x); r~0.3 con el ancho real en el PoC. Mapillary solo cubre 5 vías y casi siempre un sentido.
- Algunos tramos S2 dan ancho ~0 (no se ve calzada en 2025): cuentan como convertidos con estimado ~0; revisar.
- No es medición 2010 ni valida ninguna cifra < 5 %.
