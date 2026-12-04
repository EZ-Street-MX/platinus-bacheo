# Incierto por `fallo_algoritmo`: causa raíz de `cota_saturada:asfalto_mas_alla_de_ext` (2026-12-03)

Análisis: `scripts/analisis_incierto.py nuevo` (51 vías, motor «nuevo»). Incierto total 1 339 134 m² (18.6 % medio por vía).
Top por m²: `asfalto_mas_alla_de_ext` 444 551 (33 %, 50 vías), `via_no_visible_en_imagen` 293 574 (22 %, cambio histórico),
`interrupcion_artificial:tramo_largo` 188 752 (14 %), `supera_techo_via` 131 568 (10 %).

## Causa raíz
Inspección (recortes de ortofoto INEGI 2010 1 m, Paseo Río Sonora Norte, 3 casos, y Solidaridad): el "asfalto saturado a 35 m"
no era asfalto sino **suelo gris desnudo**. En el segmentador clásico, cuando el prior (buffer OSM más ancho que la calzada)
mezcla calzada y suelo y no hay «dos grupos» estrictos (separación < 4σ), la referencia de asfalto era la **mediana de la mezcla**
(V≈0.34, suelo ≈0.44) con tolerancia dv=0.10 → el suelo entraba como asfalto, el corredor saturaba la cota, y quedaba incierto
(o, peor, «medido» como rectángulo de 35 m sobre una calzada de ~12 m; ver Solidaridad). No era techo mal calculado.

## Corrección (`platinus/segmentacion.py`, `config.SEG_K_BIMODAL_REF/SEG_BIMODAL_REF_MIN_V`)
Con bimodalidad moderada (separación > 3.2σ intragrupo —un unimodal gaussiano da ≈2.7— y > 0.05 en V) la referencia (mediana y MAD)
se toma del **grupo oscuro de Otsu**, no de la mezcla. Sin ancho supuesto: solo evidencia de la imagen. Bandera `referencia_grupo_oscuro`.
Test sintético (no mide precisión): `test_prior_ancho_con_suelo_no_infla_asfalto` (falla sin el cambio).

## Resultados (cifras reales; antes = `nuevo`, después = `v3`, mismo índice y ortofotos)
| | antes | después |
|---|---|---|
| incierto total m² | 1 339 132 | 1 178 259 (-12 %) |
| incierto % medio por vía | 18.6 | 18.0 |
| `asfalto_mas_alla_de_ext` m² | 444 551 | 282 808 (-36 %) |
| medido (neta) total m² | 5 816 957 | 5 496 895 (-5.5 %) |
- Δ medido por vía: mediana -1 294 m² (|Δ| mediana 1 563), máx +3 894 (Paseo Río Sonora Sur), mín -59 382 (Solidaridad); 39/51 vías bajan.
- La bajada de medido es **quitar falso medido**: en Solidaridad el recorte muestra un rectángulo de ~35 m de suelo marcado «medido»
  sobre una calzada de ~12 m; ahora sigue la calzada (aún con algo de suelo en bordes). No hay referencia independiente de positivos:
  no se afirma error.
- Banco común, partición evaluación (26 ventanas/9 calles), clásico: **FP en huellas de edificios 24.85 % -> 4.57 %** (IC95 2.3–10.3).
  % color no asfáltico 13.5 -> 12.4. OAM (n=1, referencia = el mismo clásico): IoU 0.752 -> 0.344, recall 0.98 -> 0.57. **Baja, pero la
  referencia OAM es artefacto**: con el código anterior marcaba como asfalto el 97 % de la ventana (155 118 de 160 000 px: suelo, techos);
  ahora 55 %. Contra la referencia OAM antigua congelada: IoU 0.387, recall 0.46. No es medida de error (README del banco).

## Riesgos / pendiente
- Sigue sobredetectando (techos/suelo claro, aún 55 % de la ventana OAM): un reflejo de que el criterio de color no basta; evaluar textura/huellas.
- Si el asfalto es más claro que el suelo del prior (asfalto viejo) la referencia oscura podría excluirlo; no observado en las ventanas.
- Siguientes: `via_no_visible_en_imagen` (22 %), `tramo_largo` (16 %).
