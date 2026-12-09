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
