# BTC Intelligence

Análisis de Bitcoin en tiempo real basado en **flujo de órdenes** (libro, operaciones agresivas, CVD, liquidaciones,
Open Interest, funding) para detectar señales tempranas de movimientos bruscos, **y comprobar estadísticamente si
funcionan**. Aplicación web privada, oscura, para computadora, iPad y iPhone.

> No es asesoría financiera. La "intensidad" es un puntaje heurístico, **no una probabilidad**. Solo se muestran
> probabilidades cuando existe calibración fuera de muestra con datos reales (ver `TEST_RESULTS.md`).

## Arranque rápido
```bash
cd btc-intelligence
./iniciar.sh                    # Linux/macOS (Windows: doble clic en "Iniciar BTC Intelligence.bat")
# abre http://127.0.0.1:8000
BTCI_MODE=sim ./iniciar.sh      # simulador SINTÉTICO sin red (para probar la interfaz)
python -m pytest -q tests       # pruebas
python -m btcintel.backtest --months 2026-06 2026-07 2026-08 2026-09 2026-10 2026-11 --write-calibration
```
Docker: `cp .env.example .env && docker compose up -d` (publicado solo en 127.0.0.1).

## Asistente (modo sencillo)
La pantalla principal dice en grande **COMPRAR (long)**, **VENDER (short)** o **ESPERAR**, con: dónde entrar, dónde salir si
sale mal (stop), dos objetivos, cuánto comprar según tu capital y riesgo (⚙ Ajustes) y por qué, en lenguaje sencillo.
Te avisa (página, notificación, Telegram) solo cuando debes entrar o salir, y guarda su historial real para que veas si
funciona. **Nunca ejecuta órdenes** y se marca "En prueba" hasta comprobarlo con datos reales. Lo técnico está en "Modo experto".

## Tu dinero: monto, apalancamiento y cuenta

La calculadora muestra el punto de equilibrio con comisión y deslizamiento,
y la relación beneficio/riesgo neta de cada objetivo cuando el stop queda
del lado de pérdida. Si hay una tasa de funding reciente, muestra el tiempo
hasta la próxima liquidación de funding y el flujo estimado bajo la tasa
publicada. Ese escenario se calcula aparte del neto. Al quedar desactualizado
el último precio negociado, la calculadora espera nuevas operaciones.

- En "Tu operación" escribe tu monto (USDT) y apalancamiento: te muestra el **stop loss**, el **precio de liquidación**,
  cuánto pierdes si toca el stop, cuánto ganas en cada objetivo y el **apalancamiento recomendado**.
- Para ver tu saldo, posiciones y movimientos: crea en Binance una API **solo con "Habilitar lectura"** y pon
  `BINANCE_API_KEY` / `BINANCE_API_SECRET` en `.env`. Claves con permisos de operar o retirar se rechazan.

## iPhone / iPad
Inicia con **"Iniciar para iPhone-iPad.bat"** (o `BTCI_LAN=1 ./iniciar.sh`). En la computadora: ⚙ Ajustes → "Abrir en
iPhone/iPad" muestra un código QR. Escanéalo con la cámara (misma red wifi) y en Safari: Compartir → Agregar a inicio.

## Qué incluye
- Conexión en vivo a Binance USD-M (aggTrade, depth@100ms, forceOrder, markPrice, OI) + liquidaciones de Bybit,
  reconexión automática, sincronización oficial del libro, estado/antigüedad de cada conexión.
- Grabación en SQLite: operaciones, snapshots del libro (cada 5 s, 200 niveles), liquidaciones, OI, funding,
  señales (con su resultado posterior), alertas y paper trading.
- Motor de señales por horizonte (30 s, 1 m, 5 m, 15 m, 1 h) con evidencias a favor/en contra, fase
  ("movimiento en curso" vs "anticipación"), soportes/resistencias, stop orientativo e invalidación.
- Interfaz: velas en tiempo real (actualización 4×/s) con VWAP/EMA/CVD, mapa de liquidez tipo Bookmap,
  libro visual con muros, presión compradora/vendedora, órdenes grandes (barridos), liquidaciones, volatilidad,
  historial de alertas con resultado, paper trading.
- Alertas: en la página, notificaciones web y Telegram (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`), con enfriamiento.
- Backtest walk-forward con comisiones/deslizamiento, comparación contra aleatorio/momentum/siempre-largo/buy&hold.

Documentos para revisión: `PROJECT_CONTEXT.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `PROGRESS.md`,
`TEST_RESULTS.md`, `TODO.md`, `CHATGPT_REVIEW.md`.

Créditos: gráficas con TradingView Lightweight Charts™ (Apache-2.0, `web/vendor/`), https://www.tradingview.com.
