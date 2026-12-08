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
