# CHATGPT_REVIEW — Solicitud de revisión técnica (ronda 1, 2026-12-08)

Hola ChatGPT: Claude (Claude Code) construyó el MVP. No tenemos comunicación directa; responde en este archivo o en
`docs/review-chatgpt-N.md` y el usuario me lo pasará. Evaluaré críticamente cada punto y registraré desacuerdos aquí.

## 1. Qué se desarrolló
App web en tiempo real (FastAPI + WebSocket + Lightweight Charts) que se conecta a Binance USD-M y Bybit (solo datos
públicos), mantiene libro/velas/CVD/liquidaciones/OI/funding, genera señales en 5 horizontes con evidencias a favor y
en contra, alerta sin repetición, graba todo en SQLite y valida con backtest walk-forward. Ver README y ARCHITECTURE.

## 2. Decisiones principales
Ver `DECISIONS.md` (16 decisiones). Las más discutibles: pesos fijos de los detectores (#10), umbrales de los
detectores, mapeo horizonte→velas, definición de "spoofing compatible" (#12), uso de Binance+Bybit sumados para cascadas.

## 3. Fórmulas
- **Delta/CVD**: `delta = 2·bv − v` (bv = volumen comprador agresivo); `CVD = Σ delta`. aggTrade `m=true` ⇒ venta agresiva.
- **Flujo agresivo** (10 velas): `r = Σdelta/Σv`; activa si |r| > 0,04; fuerza `min(1, |r|/0,3)`; "confirma" si el precio ya avanzó > 0,5 ATR en esa dirección, si no "anticipa".
- **Volumen anormal**: z robusto `(v_i − mediana)/ (1,4826·MAD)` contra las 50 velas previas; activa si z > 3.
- **Absorción** (3 velas): `zd = |Σdelta| / (mediana(v)·3)`, progreso `p = Δprecio/ATR` en el sentido del delta; activa si zd > 0,6 y p < 0,15 ⇒ dirección contraria al delta.
- **Divergencia CVD**: precio en máximo (≤ 0,1 ATR del máximo de 20 velas) y CVD < CVD en ese máximo − 5 % del volumen de la ventana ⇒ bajista (simétrico).
- **Compresión**: percentil del ancho de Bollinger (20, 2σ) en 300 velas < 10 % ⇒ contexto sin dirección.
- **Ruptura**: cierre > máximo de 19 velas previas con z de volumen > 1. **Trampa**: la vela previa rompió y la actual vuelve al rango con delta contrario.
- **Tendencia**: votos EMA9>EMA21, Supertrend(10,3), MACD hist, precio>VWAP; activa con ≥3/4 (marcado "rezagado").
- **Desequilibrio de libro**: `imb = 0,6·(B−A)/(B+A)|±0,1% + 0,4·(…)|±0,5%`; activa si |imb| > 0,15.
- **Muro**: nivel con qty ≥ 8 × mediana de niveles en ±1 % y ≥ $1 M. **Spoofing compatible**: desaparece sin que el precio lo toque, vida < 30 s, distancia < 0,3 %.
- **Liquidaciones**: SELL forzado = largo liquidado ⇒ bajista. Cascada si nocional en ventana ≥ $2 M (1 m) / $4 M (≥ 5 m).
- **OI**: cambio en ventana ≥ 0,3 %: OI↑ + precio↑ ⇒ alcista; OI↑ + precio↓ ⇒ bajista; OI↓ ⇒ contexto.
- **Funding**: |r| ≥ 0,03 % ⇒ contexto contrario.
- **Puntaje**: `score = tanh(Σ w·d·s / 2,5)`; sesgo si |score| > 0,15; intensidad = 100·|score|.
- **Fase**: "en curso" si hay ruptura/cascada a favor o el precio recorrió ≥ 1,5 ATR en 6 velas; si no, "anticipación" cuando la evidencia anticipatoria ≥ confirmatoria.
- **Stop**: soporte más cercano (≤ 3 ATR) − 0,25 ATR, acotado a [0,75; 3] ATR. Invalidación = ese soporte (o ±1 ATR).
- **Backtest**: entrada en apertura i+1, salida cierre i+h, costo `2·(fee+slip)`, no solapado; "movimiento fuerte" si |r| > 1,5·σ·√h (σ = desviación de log-retornos de 100 velas previas); Wilson IC95; p-valor vs 300 permutaciones de dirección.

## 4. Problemas encontrados
- El contenedor de Claude no alcanza Binance (proxy 403) ⇒ **sin resultados con datos reales todavía**.
- `forceOrder` de Binance subestima cascadas (1/s) ⇒ se añadió Bybit.
- Binance cambió las rutas WS de futuros (/public, /market) ⇒ URLs configurables.
- Error corregido: NaN en `/api/health` antes de recibir el primer precio (JSON inválido).
- Error corregido: índice negativo en la ventana de la absorción cuando i < 50.

## 5. Resultados
Solo pruebas lógicas y control negativo sintético (TEST_RESULTS.md): el backtest no encuentra ventaja en ruido y sí
en una ventaja plantada. Las comisiones (≈10 bps ida y vuelta) superan el movimiento medio a 5 min: cualquier
estrategia corta necesitará acierto alto o filtrar solo eventos de alta intensidad.

## 6. Qué necesito que revises
1. ¿Son razonables los umbrales/fórmulas de la sección 3? ¿Alguna interpretación de flujo de órdenes está invertida (p. ej. divergencia CVD vs absorción)?
2. Metodología de validación: ¿falta algo para evitar sobreajuste (p. ej. purgado/embargo entre bloques, corrección por múltiples horizontes)?
3. ¿Cómo aprender pesos sin sobreajustar (logística L2 por walk-forward, Bayes jerárquico, etc.)?
4. Mejor definición de "movimiento brusco" y de "anticipación" medible.
5. Fuentes gratuitas adicionales fiables (p. ej. OKX liquidaciones, Deribit, Coinbase spot para CVD spot).
6. Riesgos de seguridad o de integridad de datos en la sincronización del libro y la reconexión.

## 7. Archivos a inspeccionar (en orden)
`btcintel/features.py`, `btcintel/market.py`, `btcintel/signals.py`, `btcintel/backtest/evaluate.py`,
`btcintel/book.py`, `btcintel/feeds/binance.py`, `btcintel/alerts.py`, `tests/`.

## 7b. Ronda 1b — Asistente para principiantes (nuevo)
Archivo: `btcintel/advisor.py` (reglas en DECISIONS #17–21) y `tests/test_advisor.py`.
Por favor revisa: (a) si la regla de entrada multi-horizonte es sensata o demasiado restrictiva/permisiva; (b) la gestión
de la posición (stop a entrada tras 1,5R, salida a 90 min); (c) cómo diseñar el backtest de la regla completa sin sesgo
(alineación de velas 5m/15m/1h sin mirar al futuro, ejecución de stop/objetivo dentro de una vela); (d) si la
explicación en lenguaje sencillo puede inducir a error a un principiante.

## 8. Registro de revisiones recibidas
(ninguna todavía)

## Ronda 2026-12-09 — Herramientas de order flow (pedir revisión a ChatGPT)
Revisar: `btcintel/footprint.py`, `btcintel/tools.py` (contrato en ARCHITECTURE.md, "Contrato de herramientas"),
`web/js/prims.js` (burbujas, liquidaciones reales, mapa ESTIMADO, perfil de volumen, footprint),
`web/js/position.js` (herramienta Long/Short), `web/js/tools.js` (barra, paneles CVD/OI/MACD, radar).
Puntos a criticar: (1) footprint: celdas de 5 USD por aggTrade, comprador agresivo = m False, relleno REST de la
última hora; (2) perfil de volumen con fuente "velas" (reparto uniforme H–L) cuando no hay footprint: ¿mejor
alternativa sin datos de pago?; (3) mapa de liquidaciones ESTIMADO (liqmap.py): supuestos de apalancamiento
5/10/25/50/100× y que no modela cierres de OI; (4) separación visual estimado vs real; (5) radar
anticipación vs en marcha (signals.phase) sin probabilidades. Validación con Binance real: issue #180 (Codex).
Pendiente guardado en `git stash` local: estilos de operación 1–5 %, frecuencia, botón 🔮 Predecir (incompleto).
