# DECISIONS (registro de decisiones; formato: decisión — motivo — alternativa descartada)

1. **Proyecto en subcarpeta `btc-intelligence/` del repo actual** — la sesión solo tiene permiso de escritura en
   `EZ-Street-MX/platinus-bacheo`; aislado para no tocar PLATINUS. — Crear repo nuevo (pendiente de confirmación del usuario).
2. **Python + asyncio + FastAPI + `websockets` + numpy** — baja latencia suficiente (BTC: ~10–200 eventos/s), un
   solo proceso, fácil de mantener; numpy para cálculos. — Node/Rust: más rápidos pero más costosos de mantener; no hace falta.
3. **Frontend sin compilación** (HTML/CSS/JS + Lightweight Charts 5.3 vendorizado) — carga instantánea, cero
   dependencias de build, funciona en iPhone. — React/Next.js: sin beneficio para una sola pantalla.
4. **SQLite WAL con escritura por lotes cada 2 s** — sin servidor, archivo único, suficiente para 1 escritor. Snapshots
   del libro comprimidos (zlib). — DuckDB para análisis posterior (puede leer SQLite); PostgreSQL innecesario.
5. **Mercado principal: Binance USD-M perpetuo** — mayor volumen de BTC, tiene liquidaciones/OI/funding. Spot queda
   configurable (`BTCI_BOOK_MARKET=spot`).
6. **URLs nuevas de futuros**: `/public` (profundidad) y `/market` (aggTrade/forceOrder/markPrice) — confirmadas en
   el código de LiquidityMapperFast (MIT, 2026). La URL antigua podría dejar de funcionar.
7. **Bybit `allLiquidation`** como fuente complementaria — Binance `forceOrder` envía como máximo 1 liquidación por
   segundo (subestima cascadas). **CoinGlass no se integra**: su API requiere clave y los planes útiles son de pago.
8. **Órdenes grandes = barridos** (operaciones consecutivas del mismo lado separadas ≤100 ms) con umbral dinámico
   p99.5 (mín. $250 K) — una orden grande se ejecuta en varios fills. Idea tomada de OpenBook (MIT).
9. **Mapa de liquidez con rejilla de precios fija** (paso ≈0,01 % fijado al arrancar) — columnas alineadas en el tiempo
   (idea de OpenBook). Render: ImageData 600×120 escalado (barato en iPhone).
10. **Puntaje, no probabilidad**: `score = tanh(Σ w·d·s / 2.5)`; probabilidad solo si hay calibración OOS (n ≥ 100).
11. **Detectores compartidos entre vivo y backtest** (`features.bar_evidence`) — lo que se valida es exactamente lo
    que se muestra. Prueba automática de ausencia de información futura.
12. **Spoofing**: solo "patrón compatible" (muro grande retirado <30 s, a <0,3 % del precio, sin ser tocado). Nunca
    se afirma manipulación.
13. **Volatilidad esperada**: se muestra solo la realizada (ATR, vol. anual, percentil de compresión) marcada como
    descriptiva; no hay modelo de pronóstico validado todavía.
14. **Datos sintéticos aislados**: modo `sim` escribe en `sim.sqlite`; `Store` rechaza mezclar fuentes; la UI muestra
    franja roja permanente; el backtest se niega a escribir calibración con datos sintéticos.
15. **Seguridad**: escucha en 127.0.0.1 por defecto; `BTCI_ACCESS_TOKEN` para acceso desde la red local; Docker
    publica solo en 127.0.0.1. Exponer a internet requiere autorización del usuario.
16. **Referencias evaluadas en GitHub** (ver PROGRESS): se reutilizan *ideas* y verificaciones de URLs, no código
    copiado (licencias GPL/AGPL de aggr, flowsurface, tradoor son incompatibles con copiar a un proyecto sin licencia definida).
17. **Asistente para principiantes (`advisor.py`)** — el usuario pidió que la app le diga LONG/SHORT en tiempo real y que sea
    muy amigable. Reglas: por defecto ESPERAR; entra solo si el compuesto 0,35·5m + 0,40·15m + 0,25·1h ≥ 0,35, 15m no va en
    contra, 1h no va en contra con fuerza, no se persigue un movimiento > 2,5 ATR, datos frescos (< 10 s) y libro sincronizado,
    relación beneficio/riesgo **neta de comisiones** ≥ 1,5. Plan: stop de la señal de 15m, objetivo 1 = 1,5R (stop a entrada al
    alcanzarlo), objetivo 2 = 2,5R o el nivel S/R previo. Sale por stop, objetivo 2, 90 min o cambio de señales (tras ≥ 3 min).
    — Alternativa descartada: mostrar el sesgo de cada horizonte por separado (confunde al principiante).
18. **Nunca ejecuta órdenes** — no hay claves de trading; ejecutar sería una acción financiera que requiere autorización expresa.
19. **"Comprobado" solo con backtest de la regla completa del asistente** (`asistente` en `backtest_report.json`), no de señales sueltas.
20. **Tamaño de posición** calculado en el navegador con capital y % de riesgo del usuario (localStorage, no sale del dispositivo);
    apalancamiento limitado a ×3 en la sugerencia.
21. **Modo sencillo por defecto**: solo asistente, gráfica con entrada/stop/objetivos e historial; avisos (página/Telegram) solo
    del asistente. Todo lo técnico pasa a "Modo experto".
22. **Calculadora con apalancamiento (`risk.py`)** — el usuario indica monto y apalancamiento; el stop sale de la ESTRUCTURA
    del mercado (soporte/resistencia 15m o 1,5 ATR, acotado a [0,75; 3] ATR), nunca del dinero. Liquidación aislada aproximada
    con mmr 0,4 % (BTCUSDT nivel 1); en posiciones reales se usa la que reporta Binance. Apalancamiento recomendado = el menor
    entre: liquidación ≥ 1,5× la distancia del stop, pérdida en stop ≤ 10 % del monto, y ×10 (tope para principiante).
23. **Cuenta de Binance en solo lectura (`account.py`)** — claves en `.env` local; se verifica `apiRestrictions` y se rechaza
    cualquier clave con permisos de operar, retirar o transferir (y se borra el secreto de memoria). Solo GET; sondeo cada 3 s
    (en lugar del user data stream, cuya ruta nueva en /private no pudimos verificar). Vigila la posición real: sin stop,
    liquidación cerca, señales en contra ⇒ aviso (máx. 1 por tipo cada 10 min).
24. **iPhone/iPad por red local** (petición explícita del usuario) — `BTCI_LAN=1` escucha en la red con contraseña obligatoria
    (generada y guardada en data/access_token.txt), URL y QR solo visibles desde la propia computadora. Exponer a internet
    sigue requiriendo autorización (opción recomendada: Tailscale, privado y con HTTPS).
25. **Varios agentes en paralelo** (petición del usuario) con archivos disjuntos: arquitecto (backtest del asistente), desarrollador
    UI (autoactualización/iPad/QR), desarrollador cuantitativo (pesos aprendidos), revisor (auditoría). Integración y commits: Claude principal.
26. **Backtest de la regla completa del asistente** (`python -m btcintel.backtest --asistente`): señales recalculadas en
    cada cierre de 5 m solo con velas cerradas; llenado a la apertura de la vela de 1 m siguiente; stop/objetivos vela a
    vela de 1 m con camino pesimista (si toca stop y objetivo en la misma vela, gana el stop); costos 2×(fee+slip);
    base aleatoria = mismas entradas/salidas con dirección al azar (2000 permutaciones). Sin libro/OI/liquidaciones
    históricos. "Comprobado" en la interfaz solo si n ≥ 100, neto > 0 y p < 0.05 con datos REALES.
27. **Auditoría (20 hallazgos)**: corregidos los críticos e importantes verificables (secretos en logs, datos viejos con
    posición, SALIR persistente 5 min, resync del libro, velas planas tras corte, alertas repetidas, trailing stop).
    Pendientes de verificar con red real: si leer /fapi exige `enableFutures` y si las órdenes stop salen en
    `openOrders` o en el servicio Algo de Binance.
28. **Contexto adicional (2026-12-09)** — `extras.py`, `feeds/extra.py`; flags `BTCI_EXTRA_FEEDS` (maestro) y `BTCI_FEED_FUTDATA|SPOT|COINBASE|DERIBIT`,
    `BTCI_BOOK_BINS`, `BTCI_RECORD_BOOK_RAW`. Solo endpoints públicos sin clave; sin scraping. Todo se GRABA (tabla `ctx` (t,clave,valor),
    única por (clave,t), con t = instante en que el dato ya era conocido; tabla `book_bins`) y `learn --from-db` lo lee con las MISMAS
    funciones que el motor (`extras.candidate_evidence`). Evidencias `kind="contexto"` con peso 0 en `signals.MICRO_W` (claves ls, taker,
    basis, spot, prem): NO entran al score ni a pro/contra (el asistente no las cita); aparecen como columnas `clave|contexto` en learn
    y en la tarjeta experta "Contexto adicional". Las direcciones (contrarian/seguimiento) son hipótesis: learn estima el signo real.
    Si el modelo aprendido se valida, las usa (vector d·s) aunque su peso de reglas siga en 0. Fuentes y formatos (docs oficiales,
    escritos de memoria sin red a los exchanges desde la nube; NO verificados contra respuestas reales):
    - Binance USD-M `GET /futures/data/{globalLongShortAccountRatio|topLongShortPositionRatio|takerlongshortRatio|basis}`
      (developers.binance.com, USDⓈ-M Futures > Market Data). Params `symbol` (basis: `pair` + `contractType=PERPETUAL`), `period=5m`,
      `limit<=500`; solo 30 días de historia. Campos: `longShortRatio`, `buySellRatio`, `basisRate`, `timestamp`. DUDA: si `timestamp`
      es inicio o fin del periodo => t = min(timestamp+5 min, recepción), causal en ambos casos.
    - Binance SPOT `<symbol>@aggTrade` (`T,p,q,m`). Va por `Engine.on_spot_trade` (NO por `on_trade`, que mezclaría spot en las velas).
      Se agrega por minuto (4 claves `flow_*`) en vez de grabar cada operación.
    - Coinbase Exchange `wss://ws-feed.exchange.coinbase.com`, `{"type":"subscribe","product_ids":["BTC-USD"],"channels":["ticker"]}`
      (docs.cdp.coinbase.com Exchange WebSocket). DUDA: que `ticker` siga sin autenticación. La prima mezcla USD vs USDT (parte de la señal).
    - Deribit `GET /api/v2/public/get_volatility_index_data?currency=BTC&start_timestamp&end_timestamp&resolution=60`
      (docs.deribit.com). DUDA: valores admitidos de `resolution` y orden de columnas `[ts,open,high,low,close]`.
    Libro agregado: `OrderBook.bins()` (±2 %, bins de 0.05 % por distancia al mid); `BinnedBook` reproduce `imbalance()` en vivo para
    bandas múltiplos de 0.05 % (0.1 % y 0.5 % del detector). `learn` lo prefiere sobre `book_snap` si existe.
29. **Régimen de mercado** (`btcintel/regime.py`, `python -m btcintel.backtest.regime_bt`): tendencia/lateral × volatilidad
    alta/baja, causal y con histéresis; se calcula con velas cerradas una vez por vela. Los multiplicadores por
    (detector, régimen) solo se aplican si `data/regime_weights.json` tiene `usar` y `datos_reales` y la fuente es real.
30. **Volatilidad esperada** (`btcintel/volmodel.py`): HAR-RV con bandas conformales; se muestra solo si
    `data/volmodel.json` dice `usar: true` (supera a EWMA con Diebold-Mariano p<0.05 y cobertura ±3 pp, datos reales).
31. **Tu operación real**: detección de apertura/cierre/cambio de stop con aviso único por cambio; lectura adicional de
    órdenes condicionales del servicio Algo (tolerante a que no exista); líneas de entrada/stop/objetivo/liquidación.
32. **Cuenta Binance y órdenes condicionales USDⓈ-M** (consulta de documentación oficial: 2026-12-09).
    - [Account Information V3](https://developers.binance.com/docs/derivatives/usds-margined-futures/account/rest-api/Account-Information-V3)
      y [Position Information V2](https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/Position-Information-V2)
      describen GET firmados de tipo `USER_DATA`. Esas fichas no establecen si Binance exige `enableFutures` para
      una clave real. La [ficha de permisos de API](https://developers.binance.com/docs/wallet/account/api-key-permission)
      enumera lectura y futuros por separado y describe restricciones de elegibilidad para futuros. La compatibilidad
      con una clave de solo lectura sigue pendiente de prueba en Binance.
      Se mantiene el rechazo de claves con permiso de operar futuros, retirar o transferir. El cliente usa HTTP GET.
    - El [registro oficial de cambios](https://developers.binance.com/docs/derivatives/change-log) anunció que
      STOP, TAKE_PROFIT y sus versiones MARKET, junto con TRAILING_STOP_MARKET, migraron a Algo Service el
      2025-12-09. Se consultan tanto [órdenes abiertas](https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/Current-All-Open-Orders)
      como [órdenes Algo abiertas](https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/Current-All-Algo-Open-Orders),
      filtradas por símbolo. Un trailing stop se identifica sin asumir un precio fijo de ejecución.
    - Si la consulta Algo falla o no devuelve una lista de órdenes, se informa que no se pudo verificar la
      protección cuando no se observa otro stop. No se emite un aviso de retirada del stop hasta verificar las órdenes.
    - La guía muestra qué porcentaje de la posición cubren nominalmente los stops de mercado de cierre.
      Usa cantidad pendiente si Binance la devuelve. Excluye stops límite, trailing y disparos al nivel de liquidación
      o más allá. La comparación se basa en los niveles reportados y no garantiza el precio de ejecución.
    - La distancia al nivel de liquidación se mide desde el precio de marca de la posición reportado por Binance.
