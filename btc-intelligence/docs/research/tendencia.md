# Time-series momentum diario (pre-registro)

Fecha pre-registro: 2026-12-09, escrito ANTES de ejecutar `python3 -m btcintel.research.trend`.
Respaldo: Moskowitz-Ooi-Pedersen 2012; Liu-Tsyvinski 2021 (cripto). Baja rotación: los costos pesan poco.

## Diseño (fijo, no se ajusta tras ver resultados)
- Datos: klines 1m Binance USD-M (data.binance.vision), BTCUSDT y ETHUSDT, resample a cierre diario UTC (solo días completos).
- Señal al cierre de t: signo de close[t]/close[t-L]-1. Posición gana el retorno t->t+1 (sin look-ahead).
- Posición = señal * min(2, 30 % / vol20d anualizada). Rebalanceo diario.
- Costos: 0.05 %/lado sobre |Δposición|; funding 0.01 %/8 h (0.03 %/día) sobre |posición|, siempre en contra (aprox., sin dato real).
- 6 configuraciones (únicas probadas): L20_LS, L60_LS, C2060_LS (media de signos 20 y 60), y sus versiones long/flat (_LF).
- Alpha Bonferroni = 0.05/6 = 0.0083.
- Nulo: permutación por bloques de 20 días de la serie de posiciones (mantiene exposición/rotación), 2000 repeticiones; p = P(Sharpe nulo >= observado).
- Walk-forward: cada año Y (con >=1 año previo) usa la config de mayor Sharpe neto en años < Y; se evalúa en Y.
- Métricas: retorno anual, Sharpe, max DD, turnover anual, % meses positivos, por año; vs buy&hold.

## Criterio de éxito (todo debe cumplirse)
p < 0.0083 en la config elegida, Sharpe OOS walk-forward > 0.5, retorno positivo en la mayoría de años OOS, y en ambos activos.
Si no: se declara resultado negativo. Limitación: BTC y ETH están muy correlacionados (no son evidencia independiente); ~6 años = pocos ciclos.

## Resultados
Corrida BTCUSDT 2020-12..2026-11 (2191 días), 2026-12-09. Costos incluidos. Buy&hold: +32 %/año, Sharpe 0.57, maxDD -77 %.

| Config | Ret/año | Sharpe neto (bruto) | MaxDD | Turnover/año (x) | Meses+ | p vs azar |
|---|---|---|---|---|---|---|
| L20_LS | 14.3 % | 0.41 (0.72) | -48 % | 63 | 47 % | 0.064 |
| L60_LS | 8.0 % | 0.23 (0.50) | -55 % | 37 | 51 % | 0.163 |
| C2060_LS | 12.8 % | 0.45 (0.69) | -43 % | 46 | 47 % | 0.065 |
| L20_LF | 15.4 % | 0.64 (0.86) | -40 % | 32 | 40 % | 0.083 |
| L60_LF | 10.4 % | 0.40 (0.59) | -45 % | 19 | 38 % | 0.201 |
| C2060_LF | 18.3 % | 0.88 (1.05) | -24 % | 21 | 32 % | 0.016 |

Walk-forward (OOS 2022-2026): Sharpe 0.63, maxDD -35 %, 4 de 5 años positivos (2022 -34 %, 2023 +77 %, 2024 +31 %, 2025 +0.2 %, 2026 +15 %).
Elige L20_LF en 2022 (año perdedor) y C2060_LF después.

ETHUSDT: descarga incompleta al cierre de esta nota; ejecutar `python3 -m btcintel.research.trend ETHUSDT` cuando `ls data/hist/klines/1m | grep -c ETH` sea 72 y anexar aquí.

## Veredicto: NO PASA (en BTC; falta ETH, pero el criterio exige ambos)
- Mejor config C2060_LF: p = 0.016 > alpha corregida 0.0083. Ninguna config supera el umbral.
- Sharpe OOS 0.63 > 0.5 y 4/5 años positivos, pero el retorno es menor que buy&hold (18 vs 32 %/año); la ventaja es menor drawdown (-24 % vs -77 %), no alfa significativo.
- El costo (~0.2-0.3 de Sharpe) sí pesa más de lo esperado: turnover alto por vol-targeting diario (rebalanceo continuo).
- Solo 2022 (OOS) y 2025 muestran que la señal no protege siempre; 6 años = pocos ciclos; el resultado es sugerente, no concluyente.

## Posible uso futuro (no cableado)
Como "sesgo de fondo diario" informativo (no señal de trade): `positions(close, (20,60), False)[-1]` al cierre UTC > 0 -> "tendencia alcista (20/60d)", = 0 -> "sin tendencia / fuera"; mostrar como contexto con la leyenda "no significativo estadísticamente (p=0.016 > 0.0083); su valor es reducir drawdown, no batir buy&hold".


## ETH (añadido 2026-12-09, 2020-12..2026-11, 2191 días, mismo diseño pre-registrado)
Buy&hold +46 %/año, Sharpe 0.60, max DD −79 %.
| Config | ret/año | Sharpe | max DD | p |
|---|---|---|---|---|
| L60_LS | +20.7 % | 0.58 | −46 % | 0.038 |
| L60_LF | +17.6 % | 0.66 | −30 % | 0.047 |
| C2060_LF | +11.5 % | 0.53 | −25 % | 0.121 |
| resto | ≤ +11 % | ≤ 0.44 | — | 0.10–0.29 |
Walk-forward OOS: Sharpe 0.43, 4/5 años positivos. **Ninguna pasa alpha 0.0083 y Sharpe OOS < 0.5 → no cumple.**
Conclusión conjunta BTC+ETH: el momentum diario reduce drawdown de forma consistente pero no muestra alfa significativo; solo como contexto informativo, sin flag.
