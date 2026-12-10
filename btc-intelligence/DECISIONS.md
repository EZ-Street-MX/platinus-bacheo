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
32. **Sesgo direccional persistente** (`btcintel/bias.py`, `python -m btcintel.backtest.bias_bt`): LONG/SHORT/SIN VENTAJA
    para movimientos de 1-5 %. Puntaje = régimen(×0.75 si lateral) × (0.40 momentum TS 24/72/168h escalado por vol
    [Moskowitz-Ooi-Pedersen 2012] + 0.30 tendencia EMA/Supertrend 1h-4h + 0.20 estructura 1h/4h/1d + 0.10 CVD 4h).
    Pesos/umbrales a priori, sin ajuste. Máquina de estados única (`_transition`) en vivo y backtest: 1 evaluación por
    cierre de 15 m, entrar ±0.30, salir <0.10, invertir cruzando ∓0.30, permanencia 4 h salvo invalidación (cierre 15 m
    tras swing 4h acotado a 1-3 ATR4h; arrastre por swing nuevo y chandelier 3 ATR4h). Niveles y funding/LS/basis solo
    como "avisos" (sin 12 meses de historia gratis para validarlos). Proyección (`projection`): objetivo = nivel fuerte
    o 2 ATR4h en [1,5] %; cono = cuantiles empíricos 8 semanas (volmodel no cubre 4h/24h) marcado "no validado".
    "Comprobado" solo si data/bias_report.json tiene datos_reales y p<0.05 (permutación circular) y supera a siempre-long
    y momentum 7d. Pendiente: correr con red a data.binance.vision (bloqueado desde la nube: proxy 403).
    Conocido: en paseo aleatorio puro hace ~0.6 cambios/día y pasa ~65 % del tiempo con sesgo (indistinguible de tendencia).
33. **Rango v2: rangecast NO cambia** (docs/research/rango_v2.md, `btcintel/research/range_v2.py`) — 8 candidatas + combinación
    pre-registradas (multi-escala, estacionalidad hora-de-semana, Parkinson, régimen, OI/funding, apalancamiento, asimetría por
    tendencia, mezcla ETH), walk-forward con embargo, bootstrap por bloques de días, Bonferroni, últimos 12 meses intocables.
    La combinación ganó en pinball (−0.4 %) pero falló la cobertura 0.78–0.82 (ETH 5m 0.777) en la prueba final → se queda C0.
    Un v3 (estacionalidad + escalas) requiere nuevo pre-registro y datos posteriores a 2026-11; no relajar el gate a posteriori.
34. **Primer paso calibrado (tp antes que stop)** (docs/research/primer_paso.md, `btcintel/research/primer_paso_bt.py`,
    módulo `btcintel/primer_paso.py`, tabla `btcintel/validated/primer_paso.json`). La fórmula de paseo aleatorio con sigma HAR
    está descalibrada 10-12 pp (sobrestima); la tabla empírica por (H, k_tp, k_stop) en unidades de sigma_H calibra < 2 pp en el
    holdout 2025-12..2026-11 (BTC/ETH, 15/60/240 min). Hora UTC 12-16 descalibra (hasta 8 pp): se usa tabla tercil-sigma×4 h
    solo donde pasó el holdout, si no prob=None. Delta, zonas micro y momentum: significativos pero < 0.15 % de Brier (no se usan).
    sigma SOLO de `primer_paso.sigma_horizonte` (HAR re-ajustado sin bloques RV=0). **Bug detectado en rangecast** (no corregido
    aquí): bloques RV=0 → log(EPS) en el HAR; el modelo 15m validado tiene smear 20.9 (sigma ~4x), 1h smear 4.2. Para el
    desarrollador: en `rangecast.fit`/`volmodel.fit_har` excluir filas con y o features <= 1e-12 (ver `primer_paso_bt.limpio`) y
    re-validar. Integración pendiente (coordinador): analizar.py mostrará prob con n_hist y calibracion_error_pp.
35. **rangecast sin bloques RV=0** (docs/research/rango_v3_rv0.md, `btcintel/research/range_v3_rv0.py`) — pre-registrado: C0 vs HAR
    con OLS sin filas RV ≤ 1e-12. Ningún empeoramiento; mejora significativa pero minúscula (BTC pinball cierre +0.004 %, máx/mín
    +0.013 %, Brier toque +0.012 %; ETH Brier +0.13 %, ECE 15m 0.0047→0.0022). Smear 21/221 → ~1.4: `sigma_pct`/`dist_sigma` ahora
    reales. Se corrigió `rangecast.fit` y se regeneró `validated/rangecast.json`. Guarda en vivo: `sigma_now` = None con tramo plano.
36. **Auto-mejora v2: marca de ajuste + primer_paso semanal** (`btcintel/modelos.py`, `autotrain.py`, docs/research/automejora.md). Los
    archivos de modelo llevan `fit_version` (rango=2 tras el fix RV=0; semáforo/primer_paso=1; ausente=1). `data/` solo manda sobre
    `validated/` si su versión es la actual Y no es más antiguo que el validado; si no, se usa el validado y se escribe `reentreno` en
    `data/automejora.json` (adelanta el próximo ciclo). Aplica en engine, `semaforo.cargar`, `primer_paso.cargar` y `autotrain.vigente`.
    primer_paso entra al ciclo semanal: tabla + HAR (sin RV=0) con barras < holdout-1h; por celda (símbolo,horizonte) gate = IC95 por
    días de dBrier, calibración holdout < 3 pp, ancla contra validado (+0.005) y rollback vía `vigilar_en_vivo`. `fiab_holdout` de lo
    instalado es la del holdout de ~4 semanas (no la de 12 meses). `snapshot["automejora"].modelos.*` añade fuente/fit_version/ultima_decision.
37. **Primer paso v2: sin fuga de selección, rejilla 0.2-4 sigma, < 2 pp por celda** (docs/research/primer_paso.md §v2). La v1 activaba
    g con el holdout (`g_ok`): las cifras de g en 2025-12..2026-11 NO son independientes. Ahora la fuente por celda tercil-sigma×4h
    (g / a1 / None) se elige SOLO con dev y el holdout solo confirma (< 2 pp). Datos >= 2026-12-01 sellados como holdout nuevo
    (evaluar una vez desde 2027-03). Rejilla 0.2-4: None a 60m sin hora 47.6 % → 1.6 %; con hora (analizar) 48.4 % por celdas
    rechazadas (deriva de nivel por hora, no ruido) → objetivo < 20 % no cumplido; no se relaja el criterio. FIT_VERSION
    primer_paso = 2. En vivo sigma = `har` (har_final), no el walk-forward (ratio 1.001). Para el desarrollador: (a) autotrain
    instala celdas sin `celdas` (ruta legada: estratos marginales del holdout de ~4 semanas a 2 pp); copiar `celdas` del validado
    solo si su fuente es a1 y no hay g reentrenada; (b) analizar puede mostrar el motivo de None de la celda.
38. **Dirección en eventos raros: NEGATIVO** (docs/research/direccion_eventos.md, 2026-12-10) — 14 eventos pre-registrados (extremos
    1m/5m con volumen/mecha, cascada OI, barridos día/Asia, aperturas EE. UU./Londres, cierres 4h/diario, proxy macro 08:30/14:00 NY,
    hueco CME) × H 15/60 = 28 pruebas, WF anual 2022-2026/05, control emparejado hora+sigma, Bonferroni 0.00179: 0 pasan (27/28 neto < 0;
    bruto -0.07..+0.08 % vs costo 0.12 %). Holdout 2026-06..11 sin abrir (sigue disponible). No se crea `btcintel/eventos.py`.
    Código `btcintel/research/eventos_bt.py` (reutilizable para nuevas hipótesis: añadir variante a `eventos()`/`VARIANTES`).
    Única pista: hueco CME a 60 min (BTC +0.03 % neto, p 0.24; ETH no replica; n 52/año) → solo con pre-registro nuevo a 24-72 h.

39. **Guarda "cuchillo / impulso en contra" en Analizar** (docs/research/guarda_impulso.md, 2026-12-10) — caso real: LONG a mercado
    tras caer 2.4 % en 90 min y perder el nivel clave. Regla en `analizar.guarda`: no hay entrada (mercado ni límite) en el lado d si
    el movimiento 30/60/90 min en contra es >= 2 sigma (primer_paso, escala sqrt(w/60)) o >= 1.5 sigma con soporte/resistencia recién
    roto por cierre 5m; el plan pasa a condicional ("long solo si recupera el piso con cierre 5m; short si pierde W"). Klines reales
    2025-01..2026-11, 67k orígenes: elegido con < 2026-06, test: dif R/origen +0.003 [IC95 bloques −0.002, +0.008], casos "lado contra
    > 2 sigma" 171 → 0, % stop en disparos 61.6 → 52.2. No es ventaja (expectativa −0.12 R/trade igual). Descartado: lado a favor del
    impulso a mercado (n.s., sería adivinar), racha 5m y EMA (n.s., redundantes), "roto" sin movimiento (72 % de planes).
    `seguir`: `invalidado` si un cierre 5m pierde el `soporte` del plan abierto; `caducado` a 240 min; `vigente` + `aviso_estado`.
    **Para el desarrollador**: (a) `feedback.resolver_lado` abre el condicional AL TRIGGER aunque el disparo es un cierre más allá:
    regala (cierre − trigger) — con fill realista "siempre condicional" pasa de +0.115 a ~0 R; corregir (entrada = cierre que dispara,
    rr1/rr2 recalculados; ver `research/guarda_impulso._r_fill`) y re-medir aprendizaje de planes. (b) web: mostrar `aviso_estado`,
    `guarda.frase` y tratar `invalidado`/`caducado` como fin (app.js:802 solo stop/obj1/obj2).
40. **Dirección 1-15 min con microestructura nueva: NEGATIVO** (docs/research/direccion_micro.md, 2026-12-10) — fuentes no probadas de
    data.binance.vision (`scripts/descargar_micro.py`, caché `data/hist/micro/`): bookDepth (H1), basis premiumIndex (H2), lead-lag spot→perp
    con flujo taker spot (H3), ETH→BTC (H4), tamaño de orden de aggTrades S/M/L (H5, solo 2025-12..), mezcla (H6) × h 1/5/15 = 18 pruebas,
    logística WF mensual + embargo 1 día, top 5 %, costo `harness.COST`, Bonferroni 0.0028: **0 pasan dev**. Precisión 51-56 % (IC95 > 0.5;
    mejor H6 h15 56.1 %, AUC 0.535) pero bruto ≤ +0.0087 %/op vs 0.12 % taker (R neta −0.53..−1.17; maker −0.16..−0.38). BSS ≤ 0.34 %.
    Holdout 2026-06..11 NO abierto (sigue intacto). No se crea `btcintel/direccion_micro.py`. Código `btcintel/research/micro_bt.py`
    (`--fase dev|final`; `final` se niega si nada pasó dev). Reutilizable: añadir rasgos en `rasgos()` con nuevo pre-registro.
41. **Niveles estables + estadística por tipo** (docs/research/niveles_v2.md, 2026-12-10). (1) `levels.NivelClaveTracker` (motor
    `_nivel_clave_tick`) y `micro_levels.MicroTracker/hold_zones`: recálculo solo al cierre 5m; se mantiene el mostrado hasta ruptura
    con cierre 5m, rival ≥ 1.3× o ≥ 60 min sin tocar; nivel clave elegido entre 0.15-1 % por puntuación sin tope. Medido (BTC 14 d):
    nivel clave 27 → 1.1 cambios/h (≤ 2 en 94 % de horas); zonas micro por rol del servidor ~1.6/h por línea. Web: `nkInfo` usa rol/roto
    del servidor. **Pendiente desarrollador**: `microShown` debe elegir por `tipo` (piso = soporte de mayor `hasta`), hoy ~21/h.
    (2) 10 tipos × 4 propiedades (imán, pausa, continuación, reacción) vs nivel aleatorio emparejado, Bonferroni 0.00125, holdout
    2026-06..11: solo **máx/mín semana · continuación** pasa (1.20×, IC95 1.08-1.34, n 416) → +0.15 y campo `estadistica` desde
    `btcintel/validated/niveles_v2.json` (regenerar: `python3 -m btcintel.research.levels_v2 --write`). Imán/pausa: negativos.
42. **Línea de tendencia en tiempo real = guía visual, sin ventaja** (docs/research/trendlines.md, 2026-12-10). `btcintel/trendlines.py`
    (`linea_dominante` pura + `TrendTracker` con histéresis: recálculo solo al cierre 5m; reemplazo por ruptura con cierre > 0.5σ15
    [`primer_paso.sigma_horizonte`], rival con ≥ toques+2 y puntaje ≥ 1.25×, o 12 h sin toque / > 6σ15). Real BTC 2021-2026:
    0.46 cambios/h, duración mediana 1.5 h. (a) toque, (b) rebote, (c) continuación tras ruptura vs control de misma geometría desplazada
    1-7 d (Bonferroni 0.0167): **0 pasan dev** (difs −0.2/−1.1/−1.3 pp); holdout NO abierto. Motor `_trend_tick` → `snapshot.tendencia_linea`
    (+`estadistica` desde `btcintel/validated/trendlines.json`); web `web/js/trend.js`, capa `trend` (grupo Niveles, encendida).
    **Para el desarrollador**: solo poner cifras en `validadas` si una nueva definición pasa dev Y holdout con su propio pre-registro.

43. **"Analizar ahora" en modo scalping por defecto + guía de posición** (docs/research/scalping.md, 2026-12-10). `analizar.MODO_PLAN="scalp"`:
    objetivo 1 = zona micro más cercana dentro de 2 σ15 (σ15 = `primer_paso.sigma_horizonte(…,15)`), si no el borde de ese rango; stop
    tras la zona que justifica + 0.5 σ15 (0.3-2 σ15); costos >= 0.12 % ida y vuelta; R:R neto < 1 -> `no_entres` (frase "NO ENTRES").
    Vida 30 min (`vida_min`; `seguir` y `feedback.plan_resolver` vía columna `fb_plan.vida_min`). `modo_plan="hora"` conserva lo previo.
    Medido 2025-01..2026-11 (elección < 2026-06): test obj.1 13 %, stop 33 %, caduca 54 %, −0.32 R/op. (igual que el previo), R/origen
    +0.040 [+0.032, +0.048] mejor solo porque opera menos (NO ENTRES 95 %). Sin ventaja: no venderlo como tal. Con posición abierta
    (`posicion=`), `guia_posicion` (salir / mover stop / tomar ganancia / mantener) sin backtest propio. Bug corregido: un plan a mercado
    nunca caducaba en `seguir` (no tenía `t_abierto`). **Para el desarrollador**: si el otro agente crea `snapshot["cambio"]`, que el
    motor lo guarde en `self.cambio` (lista de {t, dir, texto}); `engine.analizar` ya lo pasa. Re-medir: `scalping_bt` + `informe()`.

44. **Re-plan automático: no hay evidencia de que regenerar ni reemplazar planes mejore; regenerar a ciegas pierde frente a no operar**
    (docs/research/replan.md, 2026-12-10, revisado por el crítico). Simulación secuencial de una cuenta en cierres 5m (`research/
    replan_bt.py`; condicional entra al cierre 5m como `seguir`). Dev 2025-01..2026-05: P1 (σ15 ×1.5 / límite obsoleto), P2 (umbral VE
    `primer_paso`; en la práctica **salida anticipada**, +0.0031 R/h [−0.0004, +0.0066], n.s.) y P3 (guarda a mitad de vida) no superan a
    P0; P0 (regenerar al terminar) vs P_null (no operar): dev −0.082 R/h [−0.091, −0.073], holdout 2026-06..11 −0.072 [−0.088, −0.055].
    P_seg (mostrar plan solo si VE neto calibrado > 0, espera 30 min, pausa 3 pérdidas/−3 R día) = 0 operaciones: el VE bruto calibrado
    de todo plan direccional es < 0 (máx. −0.029 %), nunca cubre 0.12 %. Holdout no virgen para P2/P_seg (tabla `primer_paso` hasta
    2025-12 con holdout 2025-12..2026-12; HAR hasta 2025-11). **Para el desarrollador** (cuando se apruebe): ver "Regla en vivo" en
    replan.md — al terminar el plan pasar solo a NO ENTRES; puerta P_seg en cada cierre 5m; sin reemplazos a mitad de vida.
