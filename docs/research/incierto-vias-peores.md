# Incierto en las vías peores: qué es y qué se puede reasignar (2026-12-03)

Base: motor v4 (`data/resultados/v4`), imagen INEGI 2010 1 m RGB. Herramienta: `scripts/incierto_vias_peores.py v4 <dir>`
(m² por causa/detalle, estadística de píxeles y hoja de recortes de los mayores trozos).

## Qué es realmente (inspección visual de los 4 mayores trozos por vía + cifras v4)
| Vía | incierto m² | Dominante | Lo que se ve |
|---|---|---|---|
| Quiroga | 159 598 | 100 627 `via_no_visible` | franja sobre el eje OSM en campo verde/terreno (vía posterior a 2010); un caso con camino de grava/concreto claro |
| Fco. Serna | 75 267 | 44 020 `via_no_visible` | igual: terreno/maleza bajo el eje, sin calzada |
| Carlos Quintero Arce | 73 587 | 53 403 `via_no_visible` | mezcla: franjas verdes (camellón/césped/terreno) y calles urbanas visibles con material no asfalto o claro |
| Quijada | 16 592 | 7 492 `via_no_visible` + `cota_saturada` | calle urbana visible; tiras de cota saturada en cruces |
| Leandro P. Gaxiola | 11 520 | 6 917 `via_no_visible` | calle urbana **visible** entre casas, superficie lisa y más clara que el asfalto medido (concreto/tierra compactada probable) |
| Vado del Río | 5 111 | 5 047 `cota_saturada:asfalto_mas_alla_de_ext` | rectángulos en el borde de calzada ancha, junto a edificaciones/estacionamiento |
| Mazatán | 18 479 | 11 327 `cota_saturada` | calle urbana; rectángulos en cruces/entradas |
| Lázaro Cárdenas | 77 327 | 27 709 + 20 691 `cota_saturada` | bulevar ancho con cauce/camellón; el mayor trozo (8.6 k m², `supera_techo_via`) es un cuerpo ancho junto a la calzada |
| Paseo Río Sonora Norte | 65 683 | 52 249 `cota_saturada:asfalto_mas_alla_de_ext` | franjas de suelo gris/terreno junto a una calzada oscura angosta |

Hallazgo: `fallo_algoritmo` mezclaba (a) terreno/maleza sin calzada, (b) calles visibles de material no asfalto y (c) límites reales de la cota.

## Hallazgo negativo (importante)
Con RGB 1 m **no hay firma fiable** que separe suelo gris de asfalto: en los trozos `cota_saturada` de Paseo Río Sonora, Vado y Lázaro el
color (distancia RGB mediana, brillo, saturación) frente al asfalto medido cercano es casi idéntico (dist 0.01–0.06 en 0–1). El contraste con
los flancos tampoco separa terreno de calle (valores solapados). Solo la firma «casi todo verde, nada de pavimento» fue discriminante.
Por eso Paseo Río Sonora (52 k) y los cota_saturada quedan **incierto** (siguen siendo `fallo_algoritmo`: límite real de la cota).

## Regla implementada (`platinus/diagnostico.py`, `firma_terreno`)
Trozo con detalle `via_no_visible_en_imagen`, `tramo_largo` o `cota_saturada:*` y: veg >= 0.90, pav <= 0.10, sombra < 0.4 y, si hay asfalto
medido a <= 60 m, veg >= veg_asfalto + 0.05 (el asfalto de la misma imagen también sale «verde» por el tinte 2010; el delta evita rechazar
calzada real). Entonces `destino="rechazado"`: sale de `incierto` y no suma al total (no hay asfalto que medir), en
`geometrias_categorias["rechazado"]`, `m2_por_categoria["rechazado"]` no se añade; hay `rechazado_m2` y `rechazado_causas_m2` en la vía.
Causa: `cambio_historico` si el detalle era `via_no_visible_en_imagen` (el eje OSM es actual; la capa estimado_reciente lo cubre:
`scripts/vias_nuevas.py` lee también `rechazado`), `sin_calzada_visible` en los demás (esos no se estiman).
`tramo_largo` no rechazado deja de ser `fallo_algoritmo`: pasa a sombra/vegetacion/confusion_material por señal, o `falta_contraste`.
No implementado: reasignar calzada con oclusión a medido/inferido (ya lo hace `contexto` con firma de oclusión hasta 100 m; lo restante no tiene
evidencia sin ancho supuesto) ni detectar concreto (resultado negativo previo) ni camellón/cauce/estacionamiento (sin firma fiable).

## Verificación (51 vías, mismas ortofotos; `PLATINUS_MAPA_MOTOR=v5 python scripts/poblar_mapa.py --n 3`)
- Banco común, partición evaluación, clásico: FP huellas OSM **4.57 %** (IC95 2.3–10.3), sin cambio (el banco mide el segmentador, no esta etapa).
- Incierto 1 176 124 -> 1 053 178 m² (-122 946; mediana por vía -140, extremos -40 841 Quiroga y 0). Rechazado 120 416 m² (37 vías con > 0;
  mediana 140; máx 40 841). Medido 5 450 298 -> 5 453 374 (+3 076, solo Calle Navarrete +3 077; mediana 0; sin explicar, posible diferencia
  de ejecución v4/v5). El resto del incierto se rechaza, no pasa a medido: no se añaden m² medidos.
- Por vía: Quiroga 159 598 -> 118 757 (rech 40 841), F. Serna 75 267 -> 41 735 (33 532), C. Quintero 73 587 -> 56 579 (17 008), Quijada y Gaxiola
  <= 223, Vado 0, Mazatán 115, Lázaro 101, P. Río Sonora Norte 161.
- Causas de incierto (m²) v4 -> v5: fallo_algoritmo 671 317 -> 547 257; cambio_historico 322 893 -> 228 417; falta_contraste 43 277 -> 110 160;
  vegetacion 5 196 -> 26 968; confusion_material 2 227 -> 9 545; error_geometrico 81 434 -> 81 209.
- Rechazado: 94 091 `cambio_historico`/via_no_visible; 25 391 `sin_calzada_visible`/tramo_largo; ~900 cota_saturada.
- `scripts/vias_nuevas.py --motor v5` verificado en Quiroga (lee `rechazado`); completo: `python scripts/vias_nuevas.py --motor v5`
  (sobrescribe `data/resultados/reciente` y `docs/evaluacion/vias_nuevas.csv`; no se corrió para no pisar datos).

## Riesgos
- La firma es verde/no-pavimento en imagen 2010 sin verdad de campo: puede rechazar calle real bajo árbol denso o calzada de tierra con pasto.
  No hay referencia independiente; no se afirma precisión. Rechazado no es «medido»: solo deja de inflar el incierto.
- Calles visibles de material no asfalto (Gaxiola, parte de C. Quintero) siguen `cambio_historico`/incierto: la causa sigue siendo discutible.
- Parte del incierto (cota_saturada, 380 k) no se redujo: requiere otra evidencia (p. ej. segmentador con clase concreto/suelo).
