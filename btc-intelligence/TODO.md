# TODO (prioridad descendente)

## P1 — Verificación con datos reales (usuario/Claude local)
- [ ] Ejecutar `./iniciar.sh` en la computadora del usuario y comprobar la actividad de los cuatro feeds con `python -m btcintel.check_feeds` (ver README).
- [ ] Correr backtest real (6+ meses) y registrar en TEST_RESULTS.md, incluso si sale negativo.
- [ ] Dejar grabando ≥ 2 semanas para validar los detectores de microestructura (libro, muros, liquidaciones) con `signals.fwd_ret`.
- [x] Script de evaluación de señales en vivo (`signals` con fwd_ret/mfe/mae) por detector y horizonte.

## P1 — Asistente
- [ ] **Backtest de la regla completa del asistente** (velas 5m/15m/1h alineadas, stop/objetivos simulados con velas de 1m,
      comisiones) → sección `asistente` en `backtest_report.json`. Hasta entonces el asistente se muestra "En prueba".
- [ ] Revisar con datos reales si los umbrales (0,35 de entrada, 2,5 ATR de persecución) son razonables.

## P2 — Mejoras del motor
- [ ] Ponderaciones de evidencias aprendidas por walk-forward (regresión logística regularizada) en lugar de pesos fijos.
- [ ] CVD spot vs futuros (divergencia entre mercados); stream aggTrade spot.
- [ ] Backtest de 30 s / 1 m con aggTrades diarios (`load_aggtrade_bars`) — ya implementado el cargador.
- [ ] Usar `bookDepth` y `metrics` de data.binance.vision (OI/long-short 5 min) como características históricas.
- [ ] Modelo de volatilidad esperada (EWMA/HAR) con cobertura validada antes de mostrarlo.
- [ ] Backtest con libro grabado usando hftbacktest (MIT).

## P3 — Operación
- [ ] Mover a repositorio propio (requiere confirmación del usuario).
- [ ] Acceso privado desde iPhone fuera de casa (Tailscale/VPN; requiere autorización por exposición de red).
- [ ] Rotación/compactación de la base (operaciones crudas ≈ 1–2 GB/mes).
