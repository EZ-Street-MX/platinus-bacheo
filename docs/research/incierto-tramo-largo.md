# Incierto `interrupcion_artificial:tramo_largo` (2026-12-03)

Origen: `contexto._borde_lado`. Una racha de estaciones (cada 2 m) sin borde fiable solo se interpola si tiene asfalto fiable a
ambos lados y longitud <= `GAP_MAX_M` (40 m); si no, queda incierta con motivo `tramo_largo`. Medición: 51 vías, v3 = 189 992 m²
(14 000 trozos; mediana 6 m², p90 30 m²; los de >10 m² suman 150 k).

## Inspección (recortes INEGI 2010 1 m, v3)
- Colosio, Fco. Serna, Camino del Seri, Quiroga (4 casos): el «tramo» es **terreno natural/brecha de tierra o vegetación** (pav 0.57-0.69
  por saturación baja del suelo gris, o veg=1.0): no hay calzada asfáltica visible; incierto es correcto, la causa «fallo_algoritmo»
  es discutible (más cercano a vía no visible/cambio histórico). No se cierra: sería inventar asfalto.
- Luis Encinas (calzada real): parches compactos de sombra/árbol sobre la calzada que cortan el borde en rachas largas: **sí** son oclusión.
- Solidaridad (2 casos): rectángulos sobre suelo/brecha, sin calzada clara; se mantienen inciertos.
- No son límites de tesela INEGI (los cortes son perpendiculares al eje y coinciden con rachas de la mediana, no con hojas).

## Cambio (`platinus/contexto.py`, `config.GAP_MAX_OCLUIDO_M=100`, `FRACCION_OCLUIDO_MIN=0.6`)
La racha puede superar 40 m (hasta 100 m) solo si >= 60 % de sus estaciones tienen sombra/follaje/desconocido justo tras el asfalto
visible (firma de oclusión en la imagen) y se cumplen las demás condiciones (bilateral, sin cruce/exclusión, sin salto de ancho).
Sin firma de oclusión queda `tramo_largo`. Sin ancho supuesto: el ancho interpolado es la mediana de estaciones fiables vecinas.
Tests: `tests/test_tramo_largo_ocluido.py` (el primero falla sin el cambio).

## Resultados (cifras reales, mismas ortofotos/índice; v3 -> v4)
- Banco común, evaluación, clásico: FP huellas OSM 4.57 % (IC95 2.3–10.3), sin cambio (el banco mide el segmentador, no esta etapa).
- 51 vías: incierto 1 178 261 -> 1 176 126 m² (-2 135); medido (neta) 5 496 895 -> 5 499 017 m² (+2 122).
  Δ por vía: mediana 0; solo 5 vías cambian; extremos incierto -771 (Fco. Serna) y -694 (Quiroga); medido +770 y +692.
- `tramo_largo`: 189 992 -> 173 366 m² (parte pasa a medido y parte se reetiqueta con su motivo real, p.ej. `salto_de_ancho`).

## Conclusión y riesgos
- Efecto pequeño (0.2 % del incierto): la mayor parte de `tramo_largo` es terreno sin asfalto visible, no huecos cerrables.
- Pendiente: reclasificar esos tramos como `via_no_visible_en_imagen` (aparte, requiere evidencia de ausencia de asfalto).
- Riesgo: la interpolación bajo árbol/sombra de hasta 100 m no tiene referencia independiente; no se afirma precisión.
