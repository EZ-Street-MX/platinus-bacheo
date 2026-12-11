# TEST_RESULTS

> Regla: todo resultado indica su fuente. **SINTÉTICO = sin valor predictivo; solo valida la lógica.**

## 2026-12-09 — Pruebas automáticas: 134/134 pasan (footprint = volumen de vela, CVD coincide, MACD = referencia, POC/VAH/VAL, OI, liquidaciones real vs estimado, WS nuevos). Interfaz verificada con Playwright (iPhone 14, iPad, escritorio) sin errores de consola; solo simulador.

## 2026-12-08 (ronda 3) — Pruebas automáticas: 55/55 pasan
Nuevas: pesos aprendidos (6: recupera coeficientes, purga/embargo, causalidad, paseo aleatorio ⇒ usar=false),
backtest del asistente (8: sin lookahead, paseo aleatorio sin ventaja, tendencia plantada gana, stop gana en la misma
vela, hueco a través del stop, breakeven, entrada a la apertura siguiente, costos), auditoría (3: SALIR persistente y
aviso de datos viejos con posición, restauración de breakeven/enfriamiento, trailing stop sin stopPrice).
Todo con datos sintéticos: NO hay resultados con datos reales todavía (sin acceso a Binance desde la nube).

## 2026-12-08 — Pruebas automáticas (`python -m pytest -q tests`): 27/27 pasan
| Prueba | Qué garantiza |
|---|---|
| `test_no_lookahead` | el puntaje en i es idéntico con la serie completa o truncada en i (sin información futura) |
| `test_book_sync_futures/spot` | reglas oficiales de continuidad (pu / U=u+1) y detección de huecos |
| `test_imbalance_and_walls` | desequilibrio; muro detectado; retiro sin ser tocado ⇒ "compatible con spoofing" |
| `test_aggressor_convention_and_gaps` | m=True ⇒ venta agresiva; velas vacías rellenadas |
| `test_resample_and_kline_us` | remuestreo; klines con microsegundos (data.binance.vision 2025+) |
| `test_indicators` | RSI, ATR, EMA, VWAP con reinicio diario UTC |
| `test_signal_structure_and_no_fake_probability` | sin calibración ⇒ no se muestra probabilidad; stop del lado correcto |
| `test_absorption_detected` | ventas agresivas masivas sin caída ⇒ absorción alcista |
| `test_random_walk_has_no_edge` | el backtest NO inventa ventaja en un paseo aleatorio |
| `test_planted_edge_is_detected` | el backtest SÍ detecta una ventaja plantada (acierto > 55 %, p < 0,05) |
| `test_costs_and_non_overlap` | comisiones aplicadas; operaciones no solapadas |
| `test_alert_dedup_and_rearm` | sin alertas repetidas; enfriamiento; rearme por histéresis o cambio de dirección |
| `test_advisor.py` (9) | espera si hay contradicción; plan coherente con R/R ≥ 1,5; no entra con datos atrasados; no persigue; stop a entrada tras objetivo 1; sin cambios de opinión antes de 3 min; enfriamiento; objetivo ajustado a resistencia; rechaza operar si las comisiones se comen la ganancia; "comprobado" exige backtest del asistente completo |
| `test_store_refuses_mixing_sources` | la base real no acepta datos sintéticos |
| `test_server_sim_smoke` | servidor completo: REST, WebSocket (live + snapshot), página |
| `test_server_without_network_does_not_crash` | sin red: API responde (precio null), conexiones marcadas caídas, reintentos |

## Backtest con datos SINTÉTICOS (paseo aleatorio; control negativo)
Costo ida y vuelta 10 bps. Walk-forward 6 bloques.
| Horizonte | n OOS | Acierto dir. | Neto medio | Aleatorio | p vs aleatorio |
|---|---|---|---|---|---|
| 5m | 191 | 48,7 % | −10,1 bps | −10,2 bps | 0,49 |
| 15m | 711 | 50,1 % | −9,7 bps | −10,0 bps | 0,29 |
Interpretación: correcto, no hay ventaja que encontrar; además muestra que **las comisiones dominan** en horizontes cortos.

## Interfaz (Playwright, modo simulador)
Escritorio 1440 px e iPhone 14: sin errores de consola; velas, CVD, mapa de liquidez, libro, señales y alertas se actualizan.

## 2026-12-09 — Backtest con datos reales de Binance

BTCUSDT perpetuo USDⓈ-M, mayo–noviembre de 2026, costo de ida y vuelta de 10 bps.
El asistente cerró 1 036 operaciones, con un promedio neto de −10,994 bps por
operación y p = 0,7331 frente a la referencia aleatoria. Los tres horizontes
de reglas fijas registraron un neto medio negativo y ningún modelo de pesos
aprendidos cumplió los criterios walk-forward de activación.

[Fuente, comandos y resultados JSON](docs/resultados/README.md).
