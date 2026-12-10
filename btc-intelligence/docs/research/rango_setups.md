# Rango aplicado a los setups (pre-registro escrito ANTES de correr; 2026-12-09)

Objetivo: usar la predicción de rango (validada, `rango.md`) para mejorar el candidato D (setup actual) sin predecir dirección.
La dirección no tiene ventaja (`confirmacion.md`), así que cualquier mejora debe venir de elegir mejor objetivos/stops.

## Diseño (fijo, no se reoptimiza)
- Candidato D (`candidates.D_SetupActual`), misma señal horaria, una posición a la vez, `min_flip_h=12`, warmup 30 días del arnés.
- Ejecución (control y variantes): entrada límite a 0.3 ATR(1h) del precio de señal, expira 120 min, fill realista trade-through de
  1 tick (BTC 0.1, ETH 0.01), stop y tp1 del propio setup (absolutos), horizonte 48 h, costos del arnés (taker+slip 0.06 %,
  maker 0.02 % en entrada límite y tp). Se simula con `variants.sim_v` (mismas reglas conservadoras: stop gana en la misma vela).
- Modelo de rango: `rangecast` re-estimado walk-forward (`range_bt`: primeros 18 meses solo para ajustar, refit cada 90 días con
  datos cuyo futuro ya cerró antes del refit). Sin look-ahead. Todas las arms (incluido el control) se restringen a señales con
  modelo disponible, así comparten muestra y periodo.
- Control = D con esa ejecución, sin filtros.

## Hipótesis
- **H1 Filtro de realismo**: descartar la señal si tp1 está más allá del cuantil 50 % del max (long) / min (short) previsto a 24 h
  (el horizonte del modelo más cercano a las 48 h del trade; el de 24 h es el más permisivo disponible).
- **H2 Stop fuera del ruido**: si el stop está más cerca del precio que el nivel que el min (long) / max (short) a 1 h solo supera con
  prob. 10 % (precio·exp(∓σ·q90 de D/U)), alejarlo hasta ese nivel; R se recalcula con el stop nuevo (tp1 sin cambio). Si el stop
  resultante excede SP_MAX (3 %) la señal se descarta. (Interpretación: "cuantil 10 % adverso" = nivel de cola 10 % del extremo adverso.)
- **H3 H1 + H2**.

## Criterio
3 pruebas (H1,H2,H3), BTC y ETH agrupados; alpha = 0.05/3 = **0.0167** (unilateral, H0: exp R <= 0). Una hipótesis pasa solo si, con
la muestra agrupada: exp R neta > 0, p_t < alpha, p vs dirección aleatoria (permutación 20000, cada trade 50/50 entre real y espejo
con mismo timing/distancias/límite; espejo sin fill = 0 R) < alpha, exp R > 0 en BTC y en ETH por separado y en la mayoría de los
años con n >= 10. Además se reporta la diferencia contra el control (mismo periodo). Si ninguna pasa: no se toca `setup.py`.

## Resultados (corrida 2026-12-09, `python -m btcintel.research.range_setups --perm 5000`; BTC+ETH 2020-12..2026-11, trades 2022-2026)
Permutación con 5000 (los p son ~1, 20000 no cambia la conclusión). `desc` cuenta horas de señal descartadas (una misma señal se repite).
| Arm | n (BTC/ETH) | exp R neta agrupada | t | p_t | p_perm | BTC / ETH exp R | años > 0 | pasa |
|---|---|---|---|---|---|---|---|---|
| control (D) | 850/995 | -0.078 | -2.27 | 0.99 | 1.00 | -0.024 / -0.124 | 0/5 | (control) |
| H1 filtro tp1 > q50 | 307/464 | -0.246 | -4.60 | 1.00 | 1.00 | -0.191 / -0.282 | 0/5 | no |
| H2 stop a cola 10 % 1h | 824/929 | -0.039 | -1.18 | 0.88 | 0.97 | +0.010 / -0.082 | 1/5 | no |
| H3 H1+H2 | 274/413 | -0.164 | -3.55 | 1.00 | 1.00 | -0.092 / -0.212 | 0/5 | no |

## Conclusión
Ninguna hipótesis pasa. H1 empeora (-0.17 R frente al control): quedarse con setups de tp1 cercano baja el R del tp (el tp mejor
llenado no compensa) y reduce n a 40 %. H2 mejora al control +0.04 R, pero sigue < 0 y sin significancia. Con fill realista y
costos, el setup D con dirección sin ventaja no se vuelve rentable por afinar objetivos/stops con el rango: coherente con
`confirmacion.md`. No se cablea nada en `setup.py` ni se genera `btcintel/validated/range_setups.json`.
Limitaciones: tp1/stop del propio D con entrada límite 0.3 ATR (no se probó otra ejecución, por pre-registro); filtro H1 con el
modelo de 24 h (no el de 4 h).
