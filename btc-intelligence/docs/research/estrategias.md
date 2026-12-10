# Generar trades de BTC perp "posibles": comparación de enfoques

Meta: pocas operaciones (≈ 2-12/semana), sin inversiones de dirección rápidas, stop y objetivo con razón de ser, medibles con
costos. Nada de esto está validado con datos reales; las cifras de frecuencia son órdenes de magnitud del diseño, no resultados.
Todos los datos son gratuitos (klines 1m con volumen agresor de data.binance.vision; funding/OI públicos).

| # | Enfoque (fuente) | Cuándo funciona | Trades/sem | Sobreajuste | Datos | Encaje en btcintel |
|---|---|---|---|---|---|---|
| 1 | Momentum/tendencia de series temporales (Moskowitz-Ooi-Pedersen 2012, JFE; Hurst-Ooi-Pedersen 2017) | Tendencias sostenidas, vol. creciente; sufre en laterales y reversiones en V | 0.5-3 (horizonte de días) | Bajo (1-2 parámetros: ventana) | Cierres 1h/4h/1d | `bias.py` (score momentum/tendencia) ya lo calcula |
| 2 | Tendencia HTF + retroceso a zona (pullback) | Mercado direccional: entra con mejor precio y stop corto | 3-8 | Medio (definición de zona) | 1h/4h | `structure.py`/`levels.py` zonas; candidato A |
| 3 | Ruptura de rango por volatilidad (Donchian/turtle; compresión→expansión, Crabel ORB) | Tras compresión; muchas falsas rupturas en laterales | 3-6 | Medio (ventana, umbral de compresión) | 1h, ATR | `levels.py` máx/mín previos; candidato B |
| 4 | Reversión a la media en extremos de rango/VWAP/VA (Dalton, market profile; Bollinger) | Rango sin tendencia; muere en rupturas (cola gorda) | 6-15 | Alto (muchos umbrales) | 1h + volumen | `indicators.vwap`, `levels.py` VAH/VAL; candidato C |
| 5 | Confirmación por order flow (CVD, absorción, delta en zonas; microestructura: Cont-Kukanov-Stoikov 2014 para OFI) | Como filtro en zonas; solo, el flujo 1m es ruidoso | filtra los otros | Alto si se usa como señal única | klines `bv` (CVD exacto), aggTrades | `footprint.py`, `signals.py`; entra en C |
| 6 | Filtros de régimen (tendencia vs lateral; HMM/ADX/ratio de eficiencia, Kaufman) | Evita usar reversión en tendencia y ruptura en lateral | no genera, recorta 30-60 % | Medio | Cierres | `regime.py` (sin usar aún como compuerta de candidatos) |
| 7 | Triple barrera + meta-etiquetado (López de Prado 2018, *Advances in Financial ML*, caps. 3 y 7) | Es método de EVALUACIÓN/filtrado: etiqueta tp/stop/tiempo y un 2º modelo decide tamaño/si operar | n/a | Alto si el meta-modelo es complejo; exigir purga/embargo | Cualquiera | Es el arnés (`research/harness.py`); meta-modelo solo tras tener un primario con expectativa > 0 |
| 8 | Sizing por volatilidad (vol targeting; Moreira-Muir 2017; Kelly fraccional) | Estabiliza el riesgo por trade; no crea expectativa | n/a | Bajo | ATR | `risk.py`; aquí el stop en ATR ya fija R |
| 9 | Carry/funding y OI como contexto (basis, liquidaciones) | Extremos de funding anticipan squeezes; señal débil y lenta | 0.5-2 | Medio | funding/OI públicos | `liqmap.py`, `extras.py` |

## Lectura crítica
- Con costos de 0.12 % ida y vuelta (fee 0.05 % + slippage 0.01 % por lado, supuesto), un stop de 0.5 % ya consume 0.24 R: el
  diseño debe preferir stops >= 0.6-1 % y pocos trades. Por eso A/B usan 1h/4h y no 1m.
- Anti-vaivén: una posición a la vez, no invertir dentro de 12 h tras cerrar, decisiones solo al cierre de 1h.
- Evidencia fuerte y replicada solo existe para (1) momentum de series temporales, a horizontes de semanas/meses y en cartera
  diversificada; en un solo activo cripto es ruido alto. Ruptura y reversión intradía en BTC: evidencia mixta, depende del
  periodo. El flujo (CVD) como señal predictiva de horizonte horas: poco respaldado.
- Protocolo honesto: triple barrera con costos, walk-forward mensual (config elegida solo con trades cerrados antes del mes),
  control de dirección aleatoria (misma entrada/distancias), "siempre long", Bonferroni entre candidatos, mínimo ~100 trades y
  >= 6 meses de datos; un mercado lateral/alcista/bajista distinto cada vez. No se afirma ventaja sin eso.

## Candidatos implementados (`btcintel/research/candidates.py`)
A tendencia 4h + retroceso a EMA20 1h; B ruptura de 24 h tras compresión; C reversión en VAH/VAL de 48 h con CVD en contra, tp en POC;
D setup actual (`setup.build_setup` con dirección del score de `bias.py`, solo entradas "ahora"). Comando:
`python -m btcintel.research --months 2026-03 ... 2026-11` (real) o `--synthetic` (solo mecánica).
