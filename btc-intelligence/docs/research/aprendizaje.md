# Aprendizaje de errores y aciertos (btcintel/feedback.py)

Reglas: sin inventar probabilidades; todo ajuste con datos reales resueltos, mínimo de muestra, encogimiento hacia el valor previo.

## Registro (SQLite, `fb_rango`, `fb_plan`)
- Cada proyección de cierre 10/50/90 mostrada (15m y 1h; espaciadas 15/30 min) se guarda y se resuelve con la vela 1m real del vencimiento.
- Cada plan de Analizar se guarda por escenario y se resuelve con velas 1m: stop / G1 / G2 / expiró (4 h) / no activado / cancelado, R neto, MFE/MAE (en R).
  Convención conservadora: stop y objetivo en la misma vela cuenta stop; condicional = cierre 1m más allá del trigger.

## Rango: conformal adaptativo (Gibbs & Candès 2021)
`log f += 0.03 * (err - 0.2)`, f en [0.7, 1.5], f = 1 con n < 20. Se aplica a sigma en `rangecast.forecast(..., factores)`.
Backtest walk-forward real (BTCUSDT 1m, 2022-2026, `python3 -m btcintel.feedback rango`), cobertura 10-90 del cierre, sin -> con factor:
- 1h: 0.799 -> 0.800 (2024: 0.779 -> 0.795; 2022: 0.813 -> 0.804; resto igual +-0.01).
- 15m: 0.793 -> 0.799 (2024: 0.777 -> 0.797; 2025: 0.785 -> 0.797).
Pinball 10/90 empeora ~0.4-0.5 % (el modelo base ya estaba calibrado a ~80 %): el factor corrige derivas de régimen, no mejora la nitidez. Se mantiene activo (acotado, n >= 20).

## Plan de Analizar: pesos sesgo/flujo
Acierto de componente = su signo coincide con el lado ganador (|R| >= 0.1). Con n < 30: "aprendiendo n/30", pesos 0.6/0.4 intactos.
Con n >= 30: objetivo = 0.6 + 1.5*(edge_sesgo - edge_flujo) (edge = posterior Beta(15,15) - 0.5), -0.10 al componente peor que el azar (binomial p < 0.05),
mezcla n/(n+30) hacia el prior, cota [0.2, 0.8].
Replay walk-forward (`python3 -m btcintel.feedback plan`, 1m real 2023-2025, 26k orígenes, sin zonas micro, PROXIES: sesgo = momentum 4 h, flujo = delta taker 15 m;
los componentes reales de bias/orderflow no existen históricamente):
- fijo 0.6/0.4: exp_R -0.167 (acierto 38.1 %, n=23836); aprendiendo: exp_R -0.166 (38.2 %, n=23801); diferencia 0.000 (IC95 ~0.013). Peso medio sesgo 0.577.
- Conclusión: el aprendizaje no mejora la expectativa OOS (y los proxies no tienen ventaja: exp_R < 0 por costos). Mecanismo presente pero **apagado**
  (`BTCI_FB_PLAN=1` o `feedback.PLAN_ACTIVO`); en vivo solo MIDE y reporta. Reevaluar cuando haya n >= 100 planes reales resueltos.
