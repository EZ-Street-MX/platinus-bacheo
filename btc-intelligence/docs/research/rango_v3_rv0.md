# Rango v3-RV0: ¿importa el fallo de bloques RV = 0 en `rangecast`? (pre-registro + resultados)

Fallo (DECISIONS.md #34, docs/research/primer_paso.md): bloques de 5m con RV = 0 (mantenimiento/precio plano) entran al HAR como
log(EPS) = −32 (en `y` o en las features). El modelo validado (`btcintel/validated/rangecast.json`, 2026-12-09) tiene smear
7.8/20.9/13.3/4.2/1.55/1.3 (BTC 5m..24h) y 6.2/**221**/36.6/9.5/1.56/1.29 (ETH). Recuento (script, `data/hist/levels_bt_*.npz`):
BTC 128 bloques RV=0 de 631 008; filas afectadas por horizonte: 4 con features ≤ 1e-12 y 0–7 con `y` ≤ 1e-12 (de ~52.5k). ETH: 61 bloques, 3 + 0–3 filas.

Hipótesis a priori (antes de medir): el smear es un factor CONSTANTE en sigma; las tablas de cuantiles/supervivencia se calibran en
unidades de esa misma sigma → abanico, máx/mín y prob. de toque son invariantes al smear (solo `sigma_pct` y `dist_sigma` mostrados
quedan inflados ×√smear). El único efecto posible en métricas es la distorsión de los coeficientes por esas pocas filas de alto apalancamiento.

## Pre-registro (escrito el 2026-12-09 ANTES de correr la comparación; no se cambia tras ver resultados)
**Modelos**: C0 = `rangecast.fit` vigente. CL = idéntico, pero el OLS del HAR excluye las filas de entrenamiento con `y` ≤ 1e-12 o
alguna feature log ≤ log(1e-12) (`primer_paso_bt.limpio`). Calibración (25 % final) igual en ambos. Ningún hiperparámetro nuevo.
**Datos**: klines 1m Binance USD-M BTCUSDT y ETHUSDT 2020-12-01..2026-11-30 (`data/hist/levels_bt_*.npz`).
**Protocolo**: el de `range_v2` (orígenes cada 1 h; horizontes 5m/15m/30m/1h/4h/24h; walk-forward expansivo, primer test a los
18 meses, reajuste cada 90 días; 75 % ajuste / 25 % calibración con hueco ≥ h; embargo ceil(h/1h)+1 orígenes + 24 h).
Muestra de prueba = TODO el walk-forward (2022-06..2026-11): es una corrección a priori con una sola candidata, no una búsqueda.
Secundario (informativo): solo los 12 meses 2025-12..2026-11. Orígenes de test con features ≤ log(1e-12) se excluyen en ambos (la guarda
en vivo los descarta); se reporta cuántos. Ambos modelos sobre exactamente los mismos orígenes.
**Métricas** (por símbolo; media de los 6 horizontes salvo indicación):
1. Pinball de cierre (5 cuantiles) — Δ_c = 1 − media_h(Σ CL / Σ C0).
2. Pinball de máx/mín (U/D, q 10/50/90) — Δ_e, igual.
3. Brier de prob. de toque a niveles k·sigma_unc (k = 0.5/1/1.5/2, arriba y abajo, como `range_bt`) — Δ_b, igual; y ECE (10 deciles).
4. Cobertura 10–90 de cierre y de máx/mín por horizonte.
5. Anchura media 10–90 del cierre (% del precio).
6. Cobertura condicional del cierre (5m/15m/1h): por tercil de sigma propia y por hora UTC (24 h) → desviación absoluta media respecto de 0.80.
**Significancia**: bootstrap por bloques móviles de días (10 días, 2000 réplicas, semilla 7) para Δ_c, Δ_e, Δ_b; p una cola (mejora).
**"Peor" (cualquiera bloquea el reemplazo)**, por símbolo:
- Δ_c, Δ_e o Δ_b < 0 con p_peor < 0.05 (p_peor = P*(Δ* − Δ ≤ Δ)), o < −0.5 % en punto.
- Cobertura de algún horizonte (cierre, máx o mín): |cob_CL − 0.80| > |cob_C0 − 0.80| + 0.005.
- ECE de toque: ECE_CL > ECE_C0 + 0.005.
- Anchura: CL > 1 % más ancha que C0 en algún horizonte sin que su cobertura de cierre quede más cerca de 0.80.
- Cobertura condicional: desviación media (terciles o horas) de CL > la de C0 + 0.005 en algún horizonte 5m/15m/1h.
**"Mejora con significancia"**: algún Δ (c, e o b) > 0 con p < 0.05/6 = 0.0083 (3 métricas × 2 símbolos) en algún símbolo.
**Regla**: se reemplaza `validated/rangecast.json` y se corrige `rangecast.fit` solo si NINGÚN "peor" en ningún símbolo Y hay
"mejora con significancia". Si no: el modelo se queda y se registra el negativo. En cualquier caso se añade a `rangecast` una guarda
en vivo (features ≤ log(1e-12) → ese horizonte no se muestra), porque un tramo plano reciente colapsa sigma y daría toque ≈ 0 y abanico nulo.
Código: `btcintel/research/range_v3_rv0.py` (reutiliza `range_v2`).

## Resultados (2026-12-09; `python3 -m btcintel.research.range_v3_rv0` ~10 s → `data/range_v3_rv0.json`)
~39.6k orígenes por horizonte y símbolo (2022-06..2026-11); excluidos por features RV=0: 3 (BTC) y 2 (ETH) por horizonte.
| | Δ pinball cierre | p | Δ pinball máx/mín | p | Δ Brier toque | p | "peor" |
|---|---|---|---|---|---|---|---|
| BTC | +0.004 % | 0.002 | +0.013 % | 0.001 | +0.012 % | <0.0005 | ninguno |
| ETH | +0.000 % | 0.51 | +0.009 % | 0.015 | +0.128 % | <0.0005 | ninguno |
| BTC 12 m finales | +0.004 % | 0.005 | +0.006 % | 0.02 | +0.017 % | <0.0005 | ninguno |
| ETH 12 m finales | −0.000 % | 0.58 | −0.001 % | 0.69 | +0.492 % | <0.0005 | ninguno |
- Smear en los reajustes walk-forward: C0 hasta 13.4/21.6/13.6/4.3 (BTC 5m/15m/30m/1h) y 13.8/**249**/40/10 (ETH); CL 1.2–1.75 en todos.
- Coberturas (cierre/máx/mín), anchura y cobertura condicional (tercil, hora): idénticas a ±0.001 en todos los horizontes.
- ECE de toque: igual salvo ETH 15m 0.0047 → 0.0022 (12 m finales: 0.0213 → 0.0092) y BTC 15m 0.0012 → 0.0018 (dentro de tolerancia).
**Veredicto: se cumple la regla pre-registrada (ningún "peor", mejora significativa en BTC c/e/b y ETH b) → CL reemplaza a C0.**
La hipótesis a priori se confirma: el smear es un factor de escala que las tablas normalizadas absorben; el impacto real en abanico y
máx/mín es ~0 (+0.004–0.013 %). Donde sí importaba es la prob. de toque: con sigma inflada ×√smear (×15 en ETH 15m) las distancias en
unidades de sigma se comprimen dentro de la rejilla de `surv` (paso 0.1) y la interpolación pierde resolución → Brier/ECE peores.
El efecto visible para el usuario era `sigma_pct` y `dist_sigma` (BTC 15m sigma ×3.8, ETH 15m ×12): ahora son reales.

## Cambios aplicados
- `rangecast.fit`: el OLS excluye filas con RV ≤ 1e-12 (`rangecast.limpio`, igual a `primer_paso_bt.limpio`). sigma_unc y calibración sin cambio.
- `rangecast.sigma_now` (guarda en vivo, independiente del veredicto): None si alguna feature log ≤ log(1e-12) (tramo plano ≥ 15 min,
  mantenimiento) o sigma no finita/≤ 0 → ese horizonte no se muestra (antes: sigma ~1e-7, abanico nulo y toque ≈ 0).
- `btcintel/validated/rangecast.json` regenerado con `python3 -m btcintel.research.range_bt` (todos los horizontes `usar=true`;
  smear 1.28–1.66; pinball/Brier/ECE OOS ≈ los anteriores). Tests: `tests/test_rangecast.py` (exclusión, guarda, smear < 3 en el validado).
- Pendiente (fuera de este alcance): `data/rangecast.json` local (autotrain, smear hasta 36) tiene prioridad sobre el validado en
  `engine.py`; el próximo autotrain ya usa `rc.fit` corregido. El docstring de `primer_paso.sigma_horizonte` que desaconseja
  `rangecast.sigma_now` puede actualizarse (sigue siendo correcto usar la tabla propia de primer_paso).
