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

## Contrato de herramientas (REST + WS; `footprint.py`, `tools.py`, `server.py`)
Todo pasa por `clean()`/`dumps` (sin NaN). Real y estimado separados: lo REAL lleva `"real": true` + `venue`; lo ESTIMADO `"estimado": true`.
- `GET /api/footprint?tf=1m|5m|15m|1h&limit≤300` → `{tf, step, bars:[{t,o,h,l,c,v,delta,poc,levels:[[precio,buy,sell]]}], desde_ms}`.
  step fijo por tf (1m:5, 5m:10, 15m:25, 1h:50 USD); precio de celda = límite inferior. Se construye con cada aggTrade
  (comprador agresivo = `m` False) a 1 m y celdas de 5 USD (solo celdas con volumen, 24 h, ~decenas de MB) y se agrega al vuelo.
  `desde_ms` = primera operación en footprint. En Binance real se rellena ~1 h con REST `/fapi/v1/aggTrades` (≤60 peticiones de
  peso 20, 0,6 s entre ellas, se detiene ante 418/429); las operaciones en vivo ya cubiertas por el relleno no se cuentan dos veces.
- `GET /api/vprofile?from_ms&to_ms&step` (defecto 24 h) → `{step, levels, poc, vah, val, fuente:"operaciones"|"velas"}`; con
  `fuente:"velas"` añade `aproximado:true` (volumen de cada vela 1 m repartido uniforme entre mínimo y máximo). VA = 70 %.
- `GET /api/oi?tf=5m|15m|1h&limit` → `{points:[[t,oi_btc,oi_usd]]}` (oi_usd = OI × cierre 1 m de ese instante).
- `GET /api/liquidations?hours≤48` → `{real:[{t,side:"long"|"short"(liquidado),price,qty,usd,venue,real:true}]}` (+`sintetico:true` en sim).
- `GET /api/liqmap?hours≤24` → `{estimado:true, supuestos, actual:{bins:[[precio,long_usd,short_usd]],bin_usd}, historial:[{t,bin_usd,bins}]}`;
  snapshot cada 60 s en memoria (24 h), historial a bins 4× más gruesos y ±10 % del precio.
- `GET /api/bigtrades?hours≤24` → `{min_usd, items:[{t,price,qty,usd,side:"buy"|"sell"}]}`.
- `GET /api/macd?tf&limit` → `{points:[[t,macd,signal,hist]]}` (12,26,9) sobre velas cerradas + abierta.
- WS `/ws` (adicional a los mensajes previos): `{type:"fp",tf,bar}` cada 250 ms (1m/5m/15m, si cambió), `{type:"trade_big",item}`,
  `{type:"liq",item}` (real), `{type:"oi",point:[t,oi_btc,oi_usd]}` al instante (`Engine.listeners`).
Modo sim produce todo lo anterior (sintético). Pruebas: `tests/test_tools_api.py`.
