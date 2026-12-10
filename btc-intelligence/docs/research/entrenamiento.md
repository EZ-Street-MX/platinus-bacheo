# Entrenamiento (ML) sobre datos reales — resultado NEGATIVO

Datos: Binance USD-M BTCUSDT klines 1m, 2025-12..2026-11 (12 meses reales). Código: `btcintel/ml/` (features causales, triple barrera,
walk-forward purgado, logística L2 en numpy + calibración isotónica propia; sklearn no está instalado). Reporte: `data/ml_report.json`
(fuera de git), modelos en `models/` (ignorado por git). Reproducir: `python -m btcintel.ml.train --months 2025-12 ... 2026-11 [--tf 15m] [--mode dir|meta|both]` (~20 s).

## Método
- Features al cierre de la vela (sin look-ahead; test lo verifica): retornos 1/4/12/24/72, ATR%, ratio vol, posición en rango 24/120,
  distancia a EMA20/50/200 en ATR, TSMOM, delta taker (vela, 12 velas), pendiente CVD 24, volumen relativo, hora/día, y (solo 1h) bias/estructura/tendencia/flujo de `bias.score_series`.
  Funding: no hay en caché -> no usado. `data/hist/delta_1m*` no existía -> no usado (el delta de klines taker_buy ya está incluido).
- Etiqueta: triple barrera, stop = 1.5 ATR14 (acotado 0.3-3 %), tp = 2R, horizonte 48 h, entrada al open del 1m siguiente, costo 0.06 %/lado, empate stop/tp = stop (arnés de `research/harness.sim`). y = R neto > 0.
- Modos: `dir` (un modelo long y uno short sobre todas las horas) y `meta` (meta-label sobre las señales de D_setup_actual, 1085 muestras, features + dir + interacción).
- Walk-forward mensual, 3 meses mínimos de entrenamiento (9 meses OOS). Purga: solo se entrena con etiquetas terminadas antes de inicio(M) − 24 h; dentro del train, tramo `fit` (λ por logloss) y tramo `cal` posterior (isotónica + umbral p elegido con max R medio, ≥30 muestras). Política OOS: una posición a la vez, entra si p ≥ umbral del train. Permutación: se barajan las p entre muestras OOS (2000), R reales.

## Resultados OOS (1h)
| modo | AUC OOS | Brier vs base | trades | exp R neta | sin filtro | p perm |
|---|---|---|---|---|---|---|
| dir long / short | 0.520 / 0.485 | 0.2326 vs 0.2285 / 0.2396 vs 0.2272 (peor que la tasa base) | 100 | -0.302 | -0.153 | 0.83 |
| meta sobre D | 0.458 | 0.2850 vs 0.2474 (peor) | 44 | +0.245 | -0.165 | 0.0005 (ver nota) |
| 15m dir (long/short) | 0.485 / 0.488 | peor que base | 86 | -0.321 | -0.293 | n/a |

AUC mensual dir: entre 0.42 y 0.62 sin patrón estable (≈ ruido). Meta: 0.24-0.70.

## Veredicto: NO activar
Criterio (AUC > 0.55 estable, exp R neta OOS > 0 con p < 0.01, ≥ 100 trades) no se cumple en ningún modo. Las probabilidades calibradas
quedan peor que la tasa base en Brier: los features no aportan señal predictiva OOS. El meta-label muestra exp R +0.245 con
p_perm 0.0005 pero con solo 44 trades, AUC < 0.5 (el ranking es incorrecto), 5 meses con operaciones y un mes con -1.2R: la significancia
de la permutación no es fiable (umbral por mes y pocas operaciones); es hipótesis a vigilar, no evidencia. Ocho variantes evaluadas en total (2 modos + 15m,
sin corrección formal): cualquier p ~0.01 requiere Bonferroni. No se creó `data/ml_model.json`; nada se activa en vivo.
Costo (0.12 % ida y vuelta ≈ 0.16 R con stops de ~0.75 %) domina: el R sin filtro es -0.15 a -0.29.
