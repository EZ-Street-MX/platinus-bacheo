# Probabilidad de primer paso: "toca el objetivo antes que el stop" (calibrada OOS)

Pregunta útil para el trader de 1m/5m: dado precio, objetivo (tp), stop, lado y horizonte máximo, ¿qué probabilidad REAL hay de
que el precio toque tp antes que el stop? Los campos `desde_aqui` de `analizar.py` son distancias en %, no probabilidades.

## Pre-registro (escrito ANTES de correr; 2026-12-09; código `btcintel/research/primer_paso_bt.py`)
- Datos: klines 1m Binance USD-M BTCUSDT y ETHUSDT 2020-12..2026-11 (`.cache/corto_*.npz`, mismas velas que `ml/corto.py`, con taker_buy).
- Orígenes: cierre de cada bloque de 5m alineado a 15 min (uno cada 15 min). Precio = cierre del bloque. Camino = velas 1m siguientes.
- Unidad de distancia: sigma_H = sqrt(F_H·h) del HAR-RV de `rangecast`/`volmodel` (mismas features), re-estimado walk-forward
  (expansivo, primer ajuste a 18 meses, refit cada 90 días, entrenamiento sin orígenes cuyo futuro entra al test). Horizontes
  máximos H = 15, 60, 240 min (h = 3, 12, 48 bloques), es decir el "rango pronosticado" de 15m/1h/4h en las mismas unidades que
  muestra la app (`rangecast.sigma_now`).
- Rejilla de configuraciones: k_tp, k_stop ∈ {0.5, 1, 1.5, 2, 3} × sigma_H (25 pares, simétricos y asimétricos), long y short.
  Resultado y = 1 si el máximo (long) toca tp antes de que el mínimo toque el stop y dentro de H; 0 si gana el stop, si no toca
  ninguno, o si ambos se tocan en la MISMA vela 1m (conservador; se reporta la tasa de ambigüedad).
- Pares de interpolación (solo verificación en el holdout): k ∈ {0.75, 1.25, 2.5} cruzados, no usados para ajustar.
- Modelos (todos causales):
  - **a0 nulo teórico**: fórmula de barrera doble de Brown sin deriva, P = b/L − Σ 2(−1)^{n+1}/(nπ)·sin(nπb/L)·exp(−n²π²/(2L²)),
    a = k_tp, b = k_stop, L = a+b (en unidades sigma_H, sigma²T = 1). Sin parámetros.
  - **a1 nulo empírico**: frecuencia histórica por (H, par) agrupando long y short (sin deriva). Es el "nulo calibrado".
  - Condicionantes (cada uno = tabla por (H, par, bin) con contracción hacia a1, pseudo-cuenta 200; bins por cuantiles del train;
    las variables direccionales se alinean al lado: positivo = a favor del trade):
    (b) régimen de volatilidad (proxy del semáforo: quintil de sigma_15 HAR en % — el semáforo es casi monótono en el rango esperado);
    (c) zonas micro (`micro_levels.compute_tf` 1m+5m): ¿hay zona entre precio y tp? ¿hay zona entre stop y precio? (4 bins);
    (d) desequilibrio de flujo: (Σ taker_buy·2 − Σ vol)/Σ vol de los 15 min previos, alineado al lado, quintiles
        (`data/hist/delta_1m` solo cubre 2 meses; el taker_buy de klines es el delta real, ver entrenamiento_corto.md);
    (e) hora del día UTC (6 bins de 4 h);
    (f) momentum: retorno log de los 60 min previos / sigma_60, alineado al lado, quintiles.
- Etapa 2 (walk-forward con embargo): bloques de test de 90 días desde 2023-06-01 hasta 2025-11-30; entrenamiento = todos los
  orígenes OOS de la etapa 1 con t < inicio_test − (1 día + H). **Holdout intocable**: 2025-12-01..2026-11-30, se evalúa una sola
  vez al final, con modelos entrenados con todo lo anterior a 2025-12-01 menos embargo.
- Métricas: Brier (todas las filas H×par×lado×origen) y curva de fiabilidad con bins fijos de 0.1 (bins con n ≥ 1000).
- Criterio de un condicionante: mejora de Brier OOS (dev) frente a a1 con p < 0.01 (unilateral, Bonferroni 0.05/5) por bootstrap
  de bloques de 7 días (2000 réplicas), en BTC Y en ETH; confirmación en holdout (mejora > 0 con p < 0.05 en ambos).
- Criterio del módulo: si a1 tiene en el holdout error de calibración < 3 pp en todos los bins (por símbolo y H), se implementa
  `btcintel/primer_paso.py` con la tabla a1 entrenada hasta 2025-11-30 (la misma que se valida en el holdout).

- Adenda (antes de ver resultados, tras la auditoría de rango de 2026-12-09): la cobertura de rangecast varía por régimen de
  sigma y por hora UTC. Se añade (g) tercil de sigma_H (cortes del train) × bloque de 4 h UTC (18 bins) como corrección
  empírica, y se reporta la fiabilidad de a0/a1/g por tercil de sigma y por bloque horario. Ahora 6 condicionantes:
  alfa = 0.05/6 = 0.0083. Si a1 falla < 3 pp en algún estrato y (g) pasa el criterio, la tabla del módulo se estratifica por (g).
  La sigma es la de `rangecast.sigma_now` SIN el factor conformal (`factores` de `forecast`), igual que en la calibración.
  IC por bootstrap de bloques de 7 días (≥ 5 días, por solapamiento de orígenes).

## Incidencia antes de resultados válidos (2026-12-09)
Primera corrida dev: calibración a1 con errores de 20-35 pp. Causa: bloques de 5m con RV = 0 (mantenimiento/plano; 11-41 por año)
dan log(EPS) = -32 en el HAR y disparan el smearing; sigma_15 saltó de 0.2 % a 2.2 % desde 2024. **El mismo defecto está en el
modelo validado de `rangecast`** (15m: smear 20.9, sigma mediana 0.75 % vs ~0.19 % real; 1h smear 4.2). Corrección (solo aquí):
excluir del ajuste filas con RV <= 1e-12 (`primer_paso_bt.limpio`). Esa corrida se descartó; no se cambió nada más del diseño.
Aviso de honestidad: en el diagnóstico se imprimió la tasa (1,1) agregada por año incluyendo 2026 (holdout); no se usó para decidir.

## Resultados (corrida 2026-12-09; `python3 -m btcintel.research.primer_paso_bt dev` y `final`; ~6 min)
210 223 orígenes/símbolo; dev OOS 2023-06..2025-11 = 87 744 orígenes × 25 pares × 2 lados por H; holdout 35 024 orígenes.
Ambigüedad (ambos en la misma vela 1m) <= 0.03 %. Error de calibración = máx |p media − frecuencia| por bin de 0.1 (n >= 1000).

| Símbolo · H | Brier a0 (teórico) dev / holdout | Brier a1 (empírico) dev / holdout | Error calib. a1 holdout | a0 holdout |
|---|---|---|---|---|
| BTC 15m | 0.1131 / 0.1150 | 0.1094 / 0.1110 | 0.83 pp | 10.5 pp |
| BTC 60m | 0.1141 / 0.1151 | 0.1092 / 0.1107 | 0.61 pp | 11.1 pp |
| BTC 240m | 0.1159 / 0.1168 | 0.1103 / 0.1117 | 0.47 pp | 12.5 pp |
| ETH 15m | 0.1152 / 0.1173 | 0.1122 / 0.1135 | 1.89 pp | 10.4 pp |
| ETH 60m | 0.1174 / 0.1185 | 0.1137 / 0.1145 | 0.63 pp | 10.8 pp |
| ETH 240m | 0.1195 / 0.1209 | 0.1158 / 0.1164 | 1.51 pp | 12.2 pp |

- **a0 (paseo aleatorio + fórmula) está mal calibrado** (10-12 pp, sobrestima): con sigma HAR de RV 1m el precio toca 1 sigma_H
  solo ~21 % de las veces (teoría 31.7 %); la RV 1m incluye ruido de microestructura. Sirve de forma, no de probabilidad.
- **a1 (frecuencia empírica por par) cumple < 3 pp en el holdout en los 6 casos** → criterio del módulo cumplido.
- Estratos (holdout, a1): por tercil de sigma 0.4-3.0 pp; por hora UTC **12-16 h falla: 4.3-8.2 pp** (BTC), 3.8-7.5 pp (ETH),
  y 0-4 h a 240m (4-6 pp). La corrección g (tercil sigma × 4 h) lo arregla en 15m (BTC y ETH, máx 1.8/2.3 pp) y BTC 60m (máx 2.7),
  pero no en ETH 60m (4.5 pp en 8-12 h) ni en 240m (hasta 4.9 pp) → `g.usar` solo en BTC 15/60 y ETH 15.
- Interpolación fuera de rejilla (k = 0.75/1.25/2.5, holdout): error por bin 1.2-2.8 pp; por par máx 1.8-3.5 pp (ETH 240m 3.5).

Condicionantes, mejora relativa de Brier vs a1 (pool de H), p bootstrap bloques 7 días; criterio p < 0.0083 en BTC y ETH (dev):
| Hipótesis | BTC dev | ETH dev | BTC holdout | ETH holdout | Veredicto |
|---|---|---|---|---|---|
| (b) régimen de vol (proxy semáforo) | +0.012 % p=0.063 | +0.013 % p=0.049 | +0.035 % | +0.024 % | no pasa |
| (c) zonas micro | +0.015 % p<0.001 | +0.014 % p<0.001 | +0.014 % | +0.023 % | pasa; irrelevante (1e-5 Brier) |
| (d) delta 15m | +0.016 % p=0.001 | +0.036 % p<0.001 | +0.023 % | +0.032 % | pasa; irrelevante |
| (e) hora UTC | +0.48 % | +0.32 % | +0.36 % | +0.39 % | pasa |
| (f) momentum 60m | +0.13 % | +0.15 % | +0.08 % | +0.12 % | pasa; muy pequeño |
| (g) tercil sigma × hora | +0.49 % | +0.31 % | +0.41 % | +0.42 % | pasa (usado donde calibra) |

## Conclusión
- Lo útil es el **nulo empírico calibrado** (a1): p.ej. tp y stop a 1 sigma_H → 0.20-0.22 (no 0.5 ni 0.31); el resto es "ninguno
  toca" o stop. La dirección sigue sin ventaja: (d)/(c)/(f) son significativos por el tamaño muestral pero mueven el Brier < 0.15 %.
- La hora importa (12-16 UTC, apertura EE.UU.): la tabla marginal no es fiable ahí; el módulo usa g o devuelve None.
- Implementado `btcintel/primer_paso.py` (+ tabla `btcintel/validated/primer_paso.json`, entrenada hasta 2025-11-30 y validada en
  el holdout). sigma debe venir de `primer_paso.sigma_horizonte` (HAR de la tabla, sin factor conformal), no de `rangecast`.
- Descartes: a0 como probabilidad; (b); `rango_pronosticado` como entrada (otro pronosticador, no calibrado); horizontes fuera de
  15/60/240 y distancias fuera de 0.5-3 sigma_H (prob=None). No conectado a analizar.py ni a la web.

## v2 (2026-12-09/10): auditoría 2 — fuga de selección de g, cobertura, fiabilidad completa
Auditoría (fallos confirmados): (1) **fuga de selección**: `table_json` activaba g (`g.usar`) con p y estratos del HOLDOUT
(`g_ok`); en BTC 60m la activó con 2.7 pp por estrato. → **Las cifras de g en el holdout 2025-12..2026-11 NO son independientes**
(ese holdout quedó contaminado para g; para a1 sigue siéndolo). (2) **cobertura**: el stop por defecto de analizar (1 ATR 5m) da
ATR5/sigma60 ≈ 0.34 (mediana) → k_stop < 0.5 → prob=None en 47.6 % de los planes simulados a 60 min (97 % con stop 1 ATR; 98 % a
240 min). (3) `reliability` ocultaba bins con n < 1000. (4) en vivo el sigma sale de `har` (= `har_final`, ajuste < holdout), no del
walk-forward con el que se calibró la tabla: ratio vivo/tabla 1.001 (p5-p95 0.995-1.008), calibración con sigma vivo 0.6-1.5 pp.

Cambios pre-registrados ANTES de la corrida v2 (código `primer_paso_bt.py`, FIT_VERSION primer_paso = 2):
- Rejilla K_GRID = 0.2, 0.3, 0.5, 0.75, 1, 1.5, 2, 3, 4 sigma_H (81 pares); interpolación verificada con K_INT = 0.25, 0.4, 1.25, 2.5.
- Criterio por celda < 2 pp (antes 3 pp) en dev walk-forward Y en holdout; celda = tercil sigma (cortes del train) × bloque 4 h UTC.
- `elegir_celdas`: la fuente de cada celda se elige SOLO con dev (g si err dev < 2 pp y Brier dev <= a1; si no a1 si err dev < 2;
  si no None); el holdout solo confirma (< 2 pp, si no None), nunca elige. Sin hora_utc: tabla marginal si dev y holdout < 2 pp.
- `reliability`: todos los bins con n, IC95 (bootstrap por semanas en evaluate; binomial iid si no hay grupos) y error máximo
  sobre bins con n >= 200 (99 si ninguno). El autotrain sigue con nmin=500 en sus estratos de ~4 semanas.
- Holdout nuevo: datos >= 2026-12-01 **sellados** (hoy solo 8 días diarios en data/hist; no se miraron). Evaluar g/celdas una sola
  vez cuando haya >= 3 meses (desde 2027-03-01), con la tabla congelada de esta corrida.

Resultados v2 (`dev` + `final`, ~10 min). Ambigüedad misma vela 1m: 0.14-0.15 % a 15m (k=0.2), <= 0.01 % a 60/240m.
| Símbolo · H | a1 marginal err dev / holdout | Brier a0 / a1 holdout | celdas (de 18): g / a1 / None | interp. holdout (par máx / bins) |
|---|---|---|---|---|
| BTC 15m | 0.63 / 1.14 pp | 0.1342 / 0.1304 | 12 / 2 / 4 | 1.44 / 1.19 pp |
| BTC 60m | 0.52 / 0.57 pp | 0.1325 / 0.1286 | 8 / 1 / 9 | 0.76 / 0.53 pp |
| BTC 240m | 0.55 / 0.48 pp | 0.1335 / 0.1290 | 2 / 1 / 15 | 0.70 / 0.33 pp |
| ETH 15m | **3.79** / 1.62 pp (marginal → None) | 0.1346 / 0.1313 | 8 / 0 / 10 | 2.05 / 1.45 pp |
| ETH 60m | 0.37 / 0.59 pp | 0.1344 / 0.1309 | 8 / 3 / 7 | 0.98 / 0.50 pp |
| ETH 240m | 0.42 / 1.24 pp | 0.1357 / 0.1317 | 4 / 1 / 13 | 1.66 / 1.06 pp |
- Celdas rechazadas: la mayoría por el holdout con 2.0-3.8 pp; no es ruido: IC95 por semanas de ±1-1.4 pp y desvíos del mismo signo
  en todos los bins de la celda (cambio de nivel entre años = no estacionariedad por hora/régimen). Probado sin pre-registro (solo
  diagnóstico, no decide): tabla solo por hora (e, 6 bloques) falla igual en el holdout (BTC 60m 2 de 6 bloques: 2.45/2.2 pp).
- Condicionantes (dev, p < 0.0083 en ambos): e hora +0.31/+0.21 %, g +0.33/+0.21 %, f +0.10 %, b/c/d < 0.04 % (BTC/ETH).
- Cobertura (planes simulados de la auditoría: 400 minutos de 2026, stop 1/1.5/2/3 ATR 5m × R 0.8/1.5/3, long/short, BTC):
  | H | None sin hora_utc | None con hora_utc (como analizar) | stop 1 ATR con hora | ATR5/sigma_H p10 / p50 |
  |---|---|---|---|---|
  | 15m | 16.5 % (k_tp > 4) | 33.3 % | 20.2 % | 0.57 / 0.73 |
  | 60m | **1.6 %** (v1: 47.6 %) | **48.4 %** (celdas) | 49.8 % | 0.27 / 0.35 |
  | 240m | 32.1 % (k < 0.2) | 87.7 % | 97.1 % | 0.12 / 0.16 |
  La rejilla resuelve la cobertura (60m sin hora 1.6 %); con hora_utc el cuello es el criterio por celda: **objetivo < 20 % NO
  cumplido** a 60m mientras se exija < 2 pp por celda en un holdout de 12 meses. No se relaja el criterio.
- El horizonte 15m como opción automática no se implementó: es otra pregunta (P en 15 min ≠ en 60 min) y analizar no pasa sigma_15.
- Tabla regenerada (`validated/primer_paso.json` v2, fit_version 2; copia v1 descartada): todo lo que emite cumple < 2 pp en dev
  y holdout por celda (`criterio_calibracion_ok`); `criterio_marginal_ok` = false solo por ETH 15m (dev 3.79 pp → None sin hora).
- Siguiente paso (pre-registrar antes): tablas por celda con ventana reciente / ponderación exponencial (la deriva por hora es
  de nivel) evaluadas en el holdout sellado >= 2026-12-01; y para 240m, k mínimo 0.1.

## v2.1 (2026-12-10): respaldo marginal honesto cuando la celda de la hora da None
- Regla: si la celda tercil-sigma × 4 h no cumple < 2 pp, se usa la tabla marginal (sin ajuste por hora) y se reporta como
  `calibracion_error_pp` el error MEDIDO de la marginal EN ESA celda = max(dev walk-forward, holdout), bins n >= 200
  (`err_marginal_dev_pp`, `err_marginal_holdout_pp` por celda en `validated/primer_paso.json`; salen de `a1` de `evaluate`; números
  previos intactos, fit_version 3). Se devuelve `fuente: "marginal (sin ajuste por hora)"`, `aprox: true`; error medido > 4 pp -> None.
  Tabla de autotrain: `err_marginal_celdas_holdout_pp` (18 valores, solo holdout de ~4 semanas; 99 = sin bins n >= 200 -> None).
- Planes simulados 60 min con hora (400 minutos de 2026, 9600 planes): None **6.8 %** (era 48.4 %; de ello 1.6 % fuera de rejilla);
  44.6 % de las probabilidades mostradas son `aprox`. Error mostrado (pp) p5/p25/p50/p75/p95/máx: todas 0.85/1.34/1.64/2.18/2.51/2.69;
  solo aprox 1.34/2.14/2.18/2.47/2.69/2.69. A 240 m sigue ~70 % None (k fuera de rejilla y celdas > 4 pp).
- Honestidad: el error de la marginal es el máximo por bin de la celda, no un intervalo; sigue siendo ~1.3-2.7 pp, no < 2 pp garantizado.
