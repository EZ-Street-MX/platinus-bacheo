# Dirección a 1-15 min con fuentes de microestructura NO probadas (pre-registro escrito ANTES de correr; 2026-12-10)

Contexto: tendencia, niveles, delta taker de klines, posicionamiento OI/funding, ML de dirección (1h y 1m/5m), variantes y
confirmación ya se probaron sin ventaja neta (ver resto de `docs/research/`). Lo más cercano: `entrenamiento_corto.md` halló AUC
0.52-0.55 con precio/delta propio a 5-15 min, pero ventaja bruta ~0.01 % por operación, 10x menor que el costo taker. Aquí se prueban
**fuentes distintas** (libro, basis, spot, ETH, tamaño de orden) con el mismo rigor. No se repite lo ya probado (B0 se reporta solo
como referencia, no cuenta como hipótesis).

## Datos (oficiales y gratuitos, data.binance.vision; `scripts/descargar_micro.py`, caché `data/hist/micro/`, fuera de git)
- `bookDepth` USD-M BTCUSDT diario (snapshots ~30 s de profundidad acumulada en notional a ±1..±5 % del precio), 2023-01..2026-11.
  Por minuto: último snapshot con ts < cierre del minuto; > 120 s de antigüedad = NaN. (±0.2 % no existe en 2023: no se usa.)
- `premiumIndexKlines` 1m (basis perp-índice) y `indexPriceKlines` 1m BTCUSDT, 2023-01..2026-11.
- Klines spot BTCUSDT 1m (close, volumen, taker_buy = flujo agresor spot), 2023-01..2026-11.
- Klines USD-M 1m BTCUSDT y ETHUSDT (ya en caché `.cache/corto_*.npz`).
- `aggTrades` USD-M BTCUSDT diario 2025-12..2026-11 (12 GB, por eso solo 12 meses): notional agresor comprador/vendedor por minuto y
  por tamaño de orden taker (aggTrades consecutivos con mismo ms y lado = una orden); cortes FIJOS S < 10 k USD, M 10-100 k, L >= 100 k.
- `markPriceKlines` no se usa: mark = índice + media del basis (redundante con premium + índice).

## Partición y protocolo (fijo)
- **Holdout intocable**: 2026-06-01..2026-11-30 (últimos 6 meses). Se evalúa UNA vez, al final, solo con hipótesis que pasen desarrollo.
- Desarrollo: 2023-01-01..2026-05-31 (H5: 2025-12-01..2026-05-31). Walk-forward mensual expansivo; primer mes de test tras 6 meses de
  datos (H5: tras 3 meses). Entrenamiento = orígenes con t + h < inicio del mes − 1 día (purga + embargo de 1 día).
- Orígenes: cierre de cada minuto con minuto UTC % 5 == 4. Entrada al open del minuto siguiente; horizontes h = 1, 5, 15 min.
- Modelo por hipótesis: logística L2 (`ml/train.fit_logistic`, lambda = 100, rasgos estandarizados en train y recortados a ±5 sd),
  reentrenada cada mes. Se opera solo si |p − 0.5| >= percentil 95 de |p − 0.5| en el train (≈ 5 % de orígenes), dirección = signo(p − 0.5).
  Una posición a la vez (si la anterior no salió, se omite la señal).
- Operación (arnés `research/harness.py`, costos `harness.COST` = 0.06 %/lado taker+slippage): stop = tp = max(sigma_h, 0.10 %),
  sigma_h = desviación de los retornos log 1m de los 60 min previos × sqrt(h); salida al primer toque (stop gana si ambos en la misma
  vela 1m) o al cierre del minuto i+h. R neto = (bruto − 2·COST)/stop. Secundario informativo: costo maker 0.02 %/lado (optimista).
- Rasgos (todos causales: solo datos con cierre <= cierre del minuto i):
  - **H1 libro (bookDepth)**: desequilibrio (bid − ask)/(bid + ask) del notional a 1 %, 2 % y 5 %; cambio del desequilibrio a 1 % en 5 min
    y en 15 min. Hipótesis: más profundidad compradora cerca → sube (continuación) o absorción (el signo lo aprende el modelo en train).
  - **H2 basis (premiumIndex)**: premium del minuto i menos su media de 60 min; cambio del premium en 1 y 5 min; z del premium vs 1 día.
    Hipótesis: basis estirado revierte vía el precio del perp, o su cambio marca presión del perp que continúa.
  - **H3 lead-lag spot→perp**: r_spot − r_perp a 1 y 5 min (log); desequilibrio taker spot (2·bv − v)/v a 1 y 5 min.
  - **H4 ETH→BTC**: r_ETH − r_BTC a 1 y 5 min; desequilibrio taker ETH − BTC a 5 min (perps USD-M).
  - **H5 tamaño de orden (aggTrades)**: desequilibrio (compra − venta)/(compra + venta) de órdenes L a 1, 5 y 15 min; ídem de órdenes S a
    5 min; notional neto L de 15 min / notional total de 15 min. (Solo 12 meses: potencia menor, se declara.)
  - **H6 mezcla**: todos los rasgos de H1-H4 juntos (H5 excluido por su ventana corta).
  - B0 referencia (ya probado, NO cuenta): r_perp 1 y 5 min, desequilibrio taker perp 5 min.
- Orígenes con algún rasgo no finito se excluyen de esa hipótesis (no se imputa).

## Métricas pre-registradas (por hipótesis y horizonte; OOS concatenado)
1. **Precisión direccional** en operaciones (signo(d) = signo del retorno a h; retornos 0 excluidos), IC95 por bootstrap de bloques
   de día (2000 réplicas).
2. **Expectativa neta en R** tras costos (y en %), p_boot (bootstrap por días, centrado, una cola) y **p_azar** (control de dirección
   aleatoria: cada operación se sortea 50/50 entre su R real y el R de la dirección contraria simulada con el mismo timing/distancias;
   5000 réplicas).
3. **Brier** de la prob. de subida (todos los orígenes elegibles) frente a la base = frecuencia de subida del train; BSS = 1 − B/B_base,
   p por bootstrap de días.
- Tests confirmatorios: 6 hipótesis × 3 horizontes = **18** → alfa Bonferroni = 0.05/18 = **0.0028**.
- **Pasa desarrollo** si: exp R neta > 0, p_boot < 0.0028, p_azar < 0.0028, límite inferior IC95 de la precisión > 0.5 y BSS > 0.
- **Pasa holdout** (solo las que pasaron desarrollo; k = cuántas): exp R neta > 0, p_boot y p_azar < 0.05/k, IC95 precisión > 0.5,
  BSS > 0, con el modelo entrenado con todo el desarrollo (menos embargo) y el umbral de ese train. Solo entonces se implementa
  `btcintel/direccion_micro.py` (flag `usar=false` hasta revisión). Si nada pasa: negativo registrado con cifras.
- Código: `btcintel/research/micro_bt.py`; reproducir: `python3 -m btcintel.research.micro_bt --fase dev` (y `--fase final`).

## Resultados (corrida única 2026-12-10; `python3 -m btcintel.research.micro_bt --fase dev`, ~4 min; `data/micro_dev.json`)
Desarrollo OOS walk-forward: H1-H4/H6/B0 2023-07..2026-05 (~1 050 días, ~307 k orígenes por horizonte); H5 2026-03..05 (91 días,
25.7 k orígenes). Faltan 4 días de bookDepth (404 en origen: 2023-02-08/09, 2024-04-18, 2026-10-08) → NaN, no imputados.
Columnas: n operaciones (≈ 5 % de orígenes); precisión direccional [IC95 bootstrap por días]; exp. bruta % por operación; exp. R neta
taker [IC95]; R con costo maker 0.02 %/lado (optimista, informativo); p_boot; p_azar; BSS en % (Brier vs base del train); AUC.
| prueba | n | precisión [IC95] | bruta % | R neta [IC95] | R maker | p_boot | p_azar | BSS % | AUC | pasa dev |
|---|---|---|---|---|---|---|---|---|---|---|
| H1_h1 | 19898 | 0.524 [0.516, 0.531] | +0.0015 | -1.112 [-1.125, -1.098] | -0.360 | 1.00 | 0.0002 | -0.040 | 0.515 | no |
| H1_h5 | 18907 | 0.535 [0.527, 0.542] | +0.0027 | -0.826 [-0.845, -0.806] | -0.263 | 1.00 | 0.0002 | +0.029 | 0.520 | no |
| H1_h15 | 13435 | 0.546 [0.537, 0.555] | +0.0049 | -0.535 [-0.554, -0.515] | -0.165 | 1.00 | 0.0026 | +0.122 | 0.529 | no |
| H2_h1 | 16101 | 0.529 [0.521, 0.537] | +0.0005 | -1.101 [-1.116, -1.086] | -0.363 | 1.00 | 0.0002 | +0.064 | 0.515 | no |
| H2_h5 | 16107 | 0.529 [0.520, 0.536] | +0.0043 | -0.839 [-0.857, -0.820] | -0.262 | 1.00 | 0.0002 | +0.066 | 0.515 | no |
| H2_h15 | 12261 | 0.529 [0.521, 0.538] | +0.0052 | -0.607 [-0.628, -0.586] | -0.189 | 1.00 | 0.0024 | +0.051 | 0.513 | no |
| H3_h1 | 20517 | 0.536 [0.528, 0.543] | +0.0018 | -1.165 [-1.172, -1.157] | -0.376 | 1.00 | 0.0002 | +0.034 | 0.519 | no |
| H3_h5 | 20596 | 0.528 [0.521, 0.535] | +0.0026 | -1.081 [-1.092, -1.069] | -0.347 | 1.00 | 0.0002 | +0.018 | 0.515 | no |
| H3_h15 | 18379 | 0.539 [0.533, 0.546] | +0.0055 | -0.865 [-0.882, -0.847] | -0.268 | 1.00 | 0.0002 | +0.113 | 0.520 | no |
| H4_h1 | 22798 | 0.512 [0.506, 0.519] | +0.0005 | -1.136 [-1.147, -1.124] | -0.374 | 1.00 | 0.0002 | +0.023 | 0.509 | no |
| H4_h5 | 21184 | 0.509 [0.503, 0.516] | +0.0012 | -0.959 [-0.978, -0.940] | -0.314 | 1.00 | 0.0174 | +0.002 | 0.505 | no |
| H4_h15 | 17752 | 0.509 [0.502, 0.516] | -0.0006 | -0.792 [-0.812, -0.771] | -0.265 | 1.00 | 0.5879 | +0.008 | 0.506 | no |
| H6_h1 | 19040 | 0.554 [0.546, 0.562] | +0.0045 | -1.096 [-1.109, -1.083] | -0.338 | 1.00 | 0.0002 | +0.056 | 0.524 | no |
| H6_h5 | 19554 | 0.549 [0.542, 0.557] | +0.0048 | -0.874 [-0.892, -0.856] | -0.269 | 1.00 | 0.0002 | +0.114 | 0.527 | no |
| H6_h15 | 15171 | 0.561 [0.553, 0.570] | +0.0087 | -0.582 [-0.602, -0.563] | -0.170 | 1.00 | 0.0002 | +0.253 | 0.535 | no |
| B0_h1 | 17221 | 0.553 [0.544, 0.560] | +0.0041 | -1.030 [-1.050, -1.011] | -0.323 | 1.00 | 0.0002 | +0.020 | 0.520 | ref. |
| B0_h5 | 17358 | 0.542 [0.535, 0.550] | +0.0053 | -0.674 [-0.696, -0.655] | -0.212 | 1.00 | 0.0002 | -0.000 | 0.515 | ref. |
| B0_h15 | 16346 | 0.536 [0.529, 0.544] | +0.0014 | -0.527 [-0.547, -0.508] | -0.174 | 1.00 | 0.3225 | +0.079 | 0.519 | ref. |
| H5_h1 | 1507 | 0.565 [0.541, 0.589] | +0.0029 | -1.168 [-1.189, -1.146] | -0.370 | 1.00 | 0.0042 | +0.330 | 0.532 | no |
| H5_h5 | 1177 | 0.541 [0.513, 0.569] | +0.0018 | -1.110 [-1.147, -1.072] | -0.363 | 1.00 | 0.2925 | +0.163 | 0.522 | no |
| H5_h15 | 965 | 0.563 [0.535, 0.590] | +0.0020 | -0.826 [-0.881, -0.770] | -0.268 | 1.00 | 0.3349 | +0.335 | 0.533 | no |

- **0 de 18 pasan desarrollo** → por el pre-registro el **holdout 2026-06..2026-11 NO se abrió** (`--fase final` lo confirma y no evalúa;
  sigue intacto para futuras hipótesis). No se crea `btcintel/direccion_micro.py`.
- Lo que SÍ hay: precisión direccional significativamente > 50 % en casi todas (IC95 excluye 0.5; p_azar ≤ 0.003 en 13 de 18): el
  libro, el basis, el spot y el tamaño de orden contienen información de dirección a 1-15 min. Mejor: **H6 mezcla h15 56.1 %
  [55.3, 57.0], AUC 0.535**; H5 (órdenes grandes) 54-56 % con n pequeño. ETH→BTC (H4) casi nada (50.9-51.2 %).
- Pero la ventaja bruta es **−0.0006 a +0.0087 % por operación** frente a 0.12 % de costo ida y vuelta taker (≥ 14x menor) y
  0.04 % maker (4.6x menor incluso en el mejor caso, H6 h15). R neta −0.53 a −1.17 (taker) y −0.16 a −0.38 (maker). La precisión del
  56 % se da en movimientos de ~0.1 % donde acertar gana centavos y la comisión cuesta pesos.
- BSS +0.00 a +0.34 %: la prob. de subida calibrada casi no se separa de 0.5 (el Brier no mejora de forma útil).
- B0 (precio/delta propio, ya probado) da 53.6-55.3 %: las fuentes nuevas no superan claramente a lo ya conocido; H6 (todas) solo
  añade ~+1 pp de precisión y +0.004 % bruto a h15.

## Conclusión
NEGATIVO con fuentes nuevas: la dirección a 1-15 min es predecible ~52-56 % pero el tamaño de la ventaja (≤ 0.01 %) es 1-2 órdenes de
magnitud menor que el costo. No hay "predicción que casi vea el futuro" con datos gratuitos; el techo observado es una moneda cargada
al 56 % sobre movimientos menores que la comisión. Cualquier uso exigiría costo ~0 (rebates de market maker de alto nivel, fuera del
alcance de un usuario minorista) y latencia de milisegundos; no es una señal operable para un trader manual de 1m/5m.
Siguiente paso con sentido (solo con pre-registro nuevo, holdout 2026-06..11 aún disponible): usar estas fuentes como **filtro de
"no operar en contra"** dentro de setups de horizonte mayor (donde el costo pesa menos en R), no como generador de señales.
