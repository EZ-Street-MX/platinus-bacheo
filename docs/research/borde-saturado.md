# Borde saturado: el motor mide calles demasiado anchas (v5 -> v6)

Fecha 2026-12-03. Hipótesis: el borde del asfalto se extiende sobre banqueta/estacionamiento/suelo claro (58 % de tramos con algún lado saturado en la cota).

## Método
- Referencia: ancho Mapillary 2023 por tramo (`docs/evaluacion/anchos_fusionados.csv`, sin cruces ni cambio S2). Partición POR VÍA, semilla 20261203 (`scripts/evaluar_borde_mapillary.py`); se elige solo con `ajuste`. Mapillary tiene su propio sesgo y obras 2010-2023: referencia relativa, no verdad de campo.
- Variantes (`PLATINUS_BORDE`, `config.BORDE_MODO`): `escalon` (corta en el primer escalón de brillo del perfil transversal, umbral 0.08, >= 3 m del eje), `escalon_cont` (exige continuidad a lo largo del eje), `sat_incierto` (el asfalto contiguo que supera el techo queda incierto, no acotado a un techo supuesto). "" = v4/v5.
- Restar banqueta: no se probó aparte; el segmentador ya excluye banqueta/concreto y el fallo es de localización del borde, no de clase.

## Resultados (error = motor - Mapillary, m; mediana/MAE; IC95 bootstrap por vía)
Solo vías con salida en cada variante (ajuste 7-8 vías, n≈70 tramos; evaluación 9 vías, n=283).

| Variante | Ajuste sesgo | Ajuste MAE | Eval sesgo (IC95) | Eval MAE (IC95) | Eval %<2 m | Incierto eval |
|---|---|---|---|---|---|---|
| v5 (base) | +5.97 | 9.37 | +5.91 (3.25..13.96) | 8.05 (5.9..13.2) | 18.7 | 4.2 % |
| escalon | +4.81 | 8.38 | +1.37 | 5.16 | 33.2 | 1.0 % |
| escalon_cont | +5.17 | 8.69 | +1.91 | 5.56 | 33.9 | 1.7 % |
| sat_incierto | +0.92 | 6.66 | +0.68 | 5.39 | 26.1 | 13.2 % |
| **escalon+sat_incierto (v6)** | **+0.70** | **6.45** | **+0.56 (-0.83..4.98)** | **4.49 (3.3..7.2)** | 35.0 | 4.2 % |
| y_comb (variante previa) | +1.41 | 6.64 | +0.92 | 4.57 | 33.2 | 4.6 % |

Elegida con ajuste: v6 = `escalon+sat_incierto` (menor |sesgo| y MAE en ajuste). Evaluación: sesgo +5.91 -> +0.56 m; MAE 8.05 -> 4.49 m. Los IC95 de v5 y v6 se solapan en parte (9 vías): mejora consistente pero con incertidumbre por pocas vías.

## Verificaciones
- FP en huellas OSM (salida de producción, 7 calles de evaluación con salida en ambos motores, `scripts/fp_huellas_motor.py`): v5 0.16 % (IC 0-0.67) -> v6 0.07 % (IC 0-0.39); no sube. El 4.57 % del banco es del segmentador y no cambia (v6 solo toca `contexto.py`).
- Referencia OAM independiente (Periférico Sur, 1 ventana, `scripts/eval_ref_oam.py`, estricta): v5 IoU 0.664, precisión 0.815, recall 0.782, superficie -4.0 %; v6 IoU 0.627, precisión 0.879, recall 0.686, superficie -21.9 %. Mejora precisión y pierde recall: con un solo sitio no es concluyente; riesgo de subestimar (el corte puede quitar carril real junto a bordillos con sombra). La referencia se recorta al corredor producido, así que los motores no se comparan sobre idéntica área.
- Tests: 411 pasados; ruff limpio en `platinus tests`.

## Re-medición 51 vías (`PLATINUS_MAPA_MOTOR=v6 poblar_mapa.py --n 3`) y `vias_nuevas.py --motor v6`
Medido+inferido: 5 502 191 -> 4 357 159 m2 (-1 145 032, -20.8 %). Incierto: 1 053 178 -> 1 183 295 m2 (+130 117, +12.4 %). Por vía: `docs/evaluacion/delta_borde_v6.csv`. Mayores caídas: Solidaridad -135 k, Quiroga -103 k, Camino del Seri -82 k, Colosio -76 k m2.

## Límites
- Referencia relativa (Mapillary 2023 vs. ortofoto 2010); ajuste con 7-8 vías; umbral 0.08 heurístico; el escalón de brillo puede confundirse con sombras, parches o cambios de pavimento (si el corte cae a menos de 1 m del borde no se aplica). Sin referencia de campo no se afirma < 5 %. El sesgo mediano ya no es el problema; el MAE 4.5 m sigue alto (solo 35 % de tramos con |error| < 2 m).
