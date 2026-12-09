# ARCHITECTURE

```
Binance USD-M WS /market ─ aggTrade, forceOrder, markPrice@1s ─┐
Binance USD-M WS /public ─ depth@100ms  + REST /fapi/v1/depth ──┤
Binance REST ─ klines (backfill), openInterest (10 s), OI hist ─┼─► Engine (asyncio, 1 proceso)
Bybit WS ─ allLiquidation (liquidaciones completas) ────────────┘     │  BarSeries 5s/15s/1m/5m/15m/1h (OHLCV + volumen agresor)
                                                                      │  OrderBook (sync oficial) + LiquidityTracker (muros)
                                                                      │  barridos (órdenes grandes), liquidaciones, OI, funding
                                                                      ├─ cada 1 s: features.py + market.py → signals.py (5 horizontes)
                                                                      ├─ alerts.py: anti-repetición, Telegram, resultado posterior, paper
                                                                      └─ storage.py: SQLite WAL por lotes (fuente única por base)
FastAPI (server.py) ── WS /ws: live 4/s · snapshot 1/s · alert inmediato ──► web/ (HTML+JS sin build, Lightweight Charts, canvas)
backtest/ ── data.binance.vision → mismos detectores (features.py) → walk-forward → calibration.json → la UI muestra probabilidad
```

## Módulos (`btcintel/`)
| Archivo | Función |
|---|---|
| `config.py` | Ajustes por variables de entorno `BTCI_*` y `.env` |
| `bars.py` | Velas con volumen comprador agresivo (CVD exacto), relleno de huecos, remuestreo, parseo de klines |
| `indicators.py` | EMA, RMA de Wilder, ATR, RSI, MACD, VWAP diario, Supertrend, ancho de Bollinger, percentil causal |
| `features.py` | `compute()` series causales; `bar_evidence()` detectores sobre velas (compartidos vivo/backtest) |
| `book.py` | Libro local (reglas spot y futuros), desequilibrio, rejilla para mapa de calor; `LiquidityTracker` |
| `market.py` | Detectores de microestructura en vivo: desequilibrio, muros, spoofing-compatible, órdenes grandes, liquidaciones, OI, funding |
| `signals.py` | Combinación → sesgo, intensidad, fase, niveles, stop, invalidación, explicación, calibración |
| `alerts.py` | Reglas de alerta, enfriamiento/histéresis, Telegram, seguimiento +30s…+1h, paper trading |
| `storage.py` | SQLite (WAL); impide mezclar datos reales y sintéticos |
| `engine.py` | Estado central y ciclo de 1 s; vistas para la UI |
| `extras.py` / `feeds/extra.py` | Contexto adicional (futures/data, CVD spot, prima Coinbase, DVOL): peso 0, grabado en `ctx` |
| `feeds/binance.py` | WebSockets/REST reales con reconexión exponencial y vigilancia de inactividad (30 s) |
| `feeds/sim.py` | Simulador sintético (solo demo/pruebas) |
| `server.py` | FastAPI + WebSocket, token de acceso opcional, PWA |
| `backtest/` | Descarga de históricos, evaluación walk-forward, línea base, calibración |

## Elección tecnológica (resumen; detalle en DECISIONS.md)
Python + asyncio + FastAPI + websockets + numpy; SQLite WAL; frontend sin compilación (HTML/JS + Lightweight Charts
5.3 vendorizado + canvas propio para el mapa de liquidez). Docker opcional. Sin React/Next (no aportan a una sola
pantalla en tiempo real y añaden build), sin PostgreSQL (un solo proceso escritor; SQLite basta y no requiere servidor).

## Mapeo horizonte → datos
| Horizonte | Velas | Peso del libro | Peso OI | Notas |
|---|---|---|---|---|
| 30 s | 5 s | alto | 0 | se calienta en vivo (~3,5 min) |
| 1 m | 15 s | alto | bajo | se calienta en vivo (~10 min) |
| 5 m | 1 m | medio | medio | backfill REST |
| 15 m | 5 m | 0 | alto | backfill REST |
| 1 h | 15 m | 0 | alto | backfill REST; funding como contexto |
