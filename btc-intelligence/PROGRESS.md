# PROGRESS

## 2026-12-08 — Fases 1–6 (MVP funcional)
- **Fase 1 – Investigación**: fuentes evaluadas (abajo). Arquitectura en ARCHITECTURE.md.
- **Fase 2 – Tiempo real y almacenamiento**: conectores Binance USD-M + Bybit, reconexión, sync del libro, SQLite.
- **Fase 3 – Motor**: 14 detectores (8 de velas + 6 de microestructura), señales en 5 horizontes.
- **Fase 4 – Web**: interfaz completa y responsiva (escritorio/iPad/iPhone con pestañas), PWA.
- **Fase 5 – Alertas**: página, notificaciones web, Telegram; enfriamiento e histéresis; resultado posterior.
- **Fase 6 – Validación**: backtest walk-forward + líneas base + calibración; paper trading y registro de señales en vivo.
- **Fase 7 – Pendiente**: ejecutar en la máquina del usuario con datos reales; ver TODO.

### Fuentes de datos (disponibilidad verificada por documentación/código, no por conexión desde aquí)
| Fuente | Gratis | Uso |
|---|---|---|
| Binance USD-M WS (aggTrade, depth@100ms, forceOrder, markPrice@1s) | sí | tiempo real |
| Binance REST (klines, depth, openInterest, openInterestHist 30 d, fundingRate) | sí | backfill/polling |
| data.binance.vision (klines, aggTrades, fundingRate, metrics, bookDepth de futuros) | sí | backtest |
| Bybit WS v5 `allLiquidation` | sí | liquidaciones completas |
| CoinGlass | requiere clave/pago | no integrado |

### Proyectos de GitHub revisados (búsqueda por estrellas, licencia y actividad)
| Repo | ★ | Licencia | Qué se tomó |
|---|---|---|---|
| tradingview/lightweight-charts | 18 k | Apache-2.0 | librería de gráficas (vendorizada) |
| Karlheinzniebuhr/LiquidityMapperFast | 176 | MIT | URLs vigentes de Binance futuros (/public, /market), formato forceOrder y Bybit allLiquidation, límite 1 liq/s |
| DegenSugarBoo/OpenBook | 218 | MIT | rejilla de precios fija para el heatmap; agrupar barridos |
| nkaz001/hftbacktest | 5 k | MIT | candidato para backtest con libro de órdenes cuando haya grabaciones (TODO) |
| Tucsky/aggr, flowsurface, tradoor | 0.5–1.9 k | GPL/AGPL | solo referencia conceptual (no copiar código) |
| nautilus_trader, vectorbt, backtesting.py | 9–32 k | LGPL/NC/AGPL | descartados: pesados o licencia restrictiva para este uso |

## 2026-12-08 (2) — Asistente y modo sencillo (petición del usuario)
- `advisor.py`: COMPRAR / VENDER / ESPERAR / ATENTO / CERRAR con plan (entrada, stop, objetivos), confianza (acuerdo entre
  señales, no probabilidad), explicación en lenguaje sencillo, bloqueos ("no persigas", "datos atrasados", "comisiones").
- Gestión automática de la recomendación: stop a entrada tras objetivo 1, cierre por stop/objetivo/tiempo/cambio de señales.
- Historial verificable del asistente (tabla `advice`, resultado neto de comisiones) y alertas solo de entrar/salir.
- Interfaz: modo sencillo por defecto, modo experto opcional, ajustes de capital/riesgo, ayuda inicial, sonido en avisos.

## 2026-12-08 (3) — Monto + apalancamiento, cuenta Binance, iPhone/iPad
- Calculadora: stop loss, liquidación, pérdida/ganancia en USDT, apalancamiento recomendado, avisos (liquidación antes del stop, saldo insuficiente, dirección contraria al asistente).
- Cuenta Binance (solo lectura): saldo, disponible, PnL, posiciones, órdenes, movimientos; bloque "Tu posición" en el asistente.
- Modo red local con contraseña y manifest dinámico (la app instalada en iOS conserva el acceso).
- En curso: 4 agentes (backtest del asistente, interfaz autoactualizable/iPad/QR, pesos aprendidos, auditoría).
