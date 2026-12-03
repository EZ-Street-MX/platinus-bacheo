# Incierto de las 51 vías: causa n.º 1 (v7, 2026-12-03)

Fuente: `data/resultados/v7/*.json` (51 vías de `docs/evaluacion/rango_m2_v7.csv`), incierto total 1 225 827 m².

## Concentración
| m² | causa \| detalle |
|---:|---|
| 376 636 (31 %) | fallo_algoritmo \| cota_saturada:asfalto_mas_alla_de_ext |
| 221 109 | cambio_historico \| via_no_visible_en_imagen |
| 207 138 | fallo_algoritmo \| cota_saturada:supera_techo_via |
| 84 821 / 75 410 | error_geometrico \| cruce_cercano / sonda_fuera_dominio |

Vías con más incierto: Quiroga 145 k, Solidaridad 127 k, Camino del Seri 99 k, Lázaro Cárdenas 70 k,
Quintero Arce 62 k, García Morales 53 k, Calle Reforma 48 k, Luis Encinas 45 k, Fco. Serna 41 k, Colosio 40 k.
La causa n.º 1 (asfalto contiguo > cota extendida de 35 m) aparece en las 10.

## Hallazgos con datos reales
1. **Color**: en 120 trozos (≥150 m², 80 k m²) la mediana (brillo, r-g, b-g) del trozo está a < 1.1 sigma robusta
   del asfalto medido de la misma vía (misma imagen INEGI 2010, 1 m): la imagen RGB no distingue trozo y calzada.
   No hay evidencia de color para resolverlos ni para rechazarlos. Siguen inciertos.
2. **Geometría OSM**: 28 % de esa causa (104 k m²) y 21 % de `supera_techo_via` están a ≤ 8 m de OTRA vía OSM
   que no es del corredor (transversales, frontales). Es pavimento de otra vía, no de la consultada: era un
   problema de topología/corredor, no de imagen.

## Corrección (sin umbrales ajustados contra Mapillary/OAM)
`medicion.otras_vias` (nuevo, usa `indice.lineas_cercanas`) entrega las otras vías OSM vehiculares con su semiancho
máximo (carriles × `ANCHO_CARRIL_MAX_M`/2 o `width`, + 1 m geométrico `CTX_OTRA_VIA_MARGEN_M`). En
`contexto.reconstruir` el asfalto saturado dentro de ese semiancho pasa de incierto a **excluido** (pavimento de
otra vía, que se mide aparte: sin doble conteo). No se promueve nada a medido. Prueba:
`tests/test_contexto.py::test_asfalto_saturado_sobre_otra_via_osm_se_excluye_no_se_mide`.

## Efecto medido
- Post-hoc sobre las 51 vías (misma función): 129 689 m² resueltos = 10.6 % del incierto
  (causa n.º 1: 74 180 m², 20 %; supera_techo 27 717; cruce_cercano 14 292; sonda_fuera_dominio 12 145).
- Reejecución real del motor en Calle de la Reforma: incierto 48 255 → 43 200 m²; excluido +5 053 m²; medido sin cambio.
- Queda ~80 % de la causa n.º 1 (≈ 300 k m²): suelo desnudo/pavimento de color indistinguible sin cruce OSM cercano.
  Siguiente evidencia posible: MDS/altura (diferencia de nivel calzada–terreno) o ortofoto con más contraste.
- Los JSON v7 no se regeneraron (requiere relote de las 51 vías); cifras = estimación con la misma geometría.
- Hipótesis: el semiancho de la otra vía es cota superior nominal, no medición.
