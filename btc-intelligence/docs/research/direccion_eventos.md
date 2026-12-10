# Dirección en eventos raros (1m/5m) — PRE-REGISTRO (escrito el 2026-12-10 ANTES de ver ningún resultado)

Pregunta: la dirección incondicional no tiene ventaja neta de costos (entrenamiento_corto.md: edge bruto ~0.01 % a 5-15 min;
confirmacion/variantes/niveles/posicionamiento.md: negativos). ¿Existe ventaja direccional **solo en momentos especiales**?
Código: `btcintel/research/eventos_bt.py` (`python3 -m btcintel.research.eventos_bt dev|final`). Solo numpy/stdlib.

## Datos
- Klines 1m Binance USD-M BTCUSDT (primario) y ETHUSDT (réplica) 2020-12-01..2026-11-30 (`.cache/corto_*.npz`, 3 155 040 velas, sin huecos).
- OI 5 min: `data/hist/posicionamiento/*_metrics.npz` (huecos: BTC 2020/2022 casi vacíos). `data/hist/delta_1m` cubre 2 meses: no se usa
  (el taker_buy de las klines es el delta real).
- **Holdout intocable: 2026-06-01..2026-11-30** (6 meses). Se abre una sola vez, al final, solo para pruebas que pasen desarrollo.
  Diciembre 2026 (diarios) sigue sellado (primer_paso.md).

## Unidad de volatilidad
sigma_15 = HAR de `btcintel/validated/primer_paso.json` (`har["15"]`, el mismo de `primer_paso.sigma_horizonte`), evaluado vectorizado
en cada bloque 5m cerrado; sigma_k = sigma_15·sqrt(k/15). Para un evento se usa el último bloque cerrado ANTES de la ventana del
movimiento (el propio movimiento no infla su sigma). Coeficientes ajustados hasta 2025-11 (3 coeficientes, solo escala: fuga despreciable,
y es exactamente lo que usaría un detector en vivo).

## Convenciones comunes (fijas)
- Evento detectado al cierre de la vela 1m i. Entrada taker al open de i+1; salida al close de i+H. **H ∈ {15, 60} min**.
- Retorno neto = d·ln(c_salida/o_entrada) − 0.12 % (0.06 %/lado, `harness.COST`). Sin slippage extra (optimista en eventos violentos).
- Sin solape dentro de una variante: tras un evento se ignoran los siguientes hasta la salida (H).
- Dirección: cada variante define una dirección base d0 (p.ej. "continuación del movimiento"). La dirección operada es
  d = s_Y·d0, con s_Y = signo de la media bruta de d0·ret de los eventos de entrenamiento (salida < 1-ene-Y − 1 día de embargo; ≥ 30 eventos).
  **Walk-forward anual**: periodos de prueba 2022, 2023, 2024, 2025, 2026-01..05; 2021 solo entrena.
- Control aleatorio emparejado: por evento, hasta 10 minutos al azar a ±15 días, hora del día a ±90 min (circular), sigma_15 en
  [0.8, 1.25]× la del evento, fuera de ±(H+5) min de cualquier entrada de la variante; misma d y mismo H. Estadístico: evento − media del control.
- Bootstrap por bloques de 7 días (semanas UTC), B = 5000, p unilateral centrado.

## Hipótesis (14 variantes × 2 horizontes = **28 pruebas**; Bonferroni alpha = 0.05/28 = **0.00179**)
Umbrales marcados [conteo] se fijan SOLO por número de eventos en BTC 2021-2025 (sin mirar retornos), antes de calcular resultados:
el valor más extremo de la rejilla con mediana anual ≥ 300 eventos (B: ≥ 200 en años con OI ≥ 50 % cubierto).
- **A1** movimiento extremo 5 min: |ln(c_i/c_{i-5})| ≥ k5·sigma_5, k5 ∈ {3,4,5,6} [conteo]. d0 = signo del movimiento.
- **A2** A1 con volumen alto: vol 5 min / media de vol 5 min de las 24 h previas ≥ mediana de ese ratio en eventos A1 de entrenamiento (WF).
- **A3** A1 con mecha de rechazo: en la vela i, mecha contra el movimiento ≥ 50 % de su rango (subida: (h−c)/(h−l) ≥ 0.5).
- **A4** movimiento extremo 1 min: |ln(c_i/c_{i-1})| ≥ k1·sigma_1, k1 ∈ {4,5,6,8} [conteo]. d0 = signo.
- **B1** cascada de liquidación aproximada: OI(τ)/OI(τ−15m) − 1 ≤ −x, x ∈ {0.5,1,1.5,2,3} % [conteo], y |ln(c(τ)/c(τ−15m))| ≥ 2·sigma_15.
  Disponible en τ+5 min (retraso conservador de la publicación). d0 = signo del movimiento de 15 min.
- **C1** barrido del máximo/mínimo del día UTC previo: primer minuto del día con high > PDH (low < PDL) y, dentro de los 30 min
  siguientes, primer cierre 1m de vuelta por debajo de PDH (encima de PDL). Uno por lado y día. d0 = contra el barrido.
- **C2** igual con máximo/mínimo de la sesión de Asia (00:00-08:00 UTC) barrido entre 08:00 y 20:00 UTC.
- **D1** apertura de EE. UU. (09:30 America/New_York, días laborables): d0 = signo del retorno de los primeros 15 min; entrada a +15 min.
- **D2** apertura de Londres (08:00 Europe/London, laborables): ídem.
- **D3** cierre de vela 4h UTC: d0 = signo del retorno de la vela 4h cerrada; entrada al open de la siguiente.
- **D4** cierre diario 00:00 UTC (= apertura de Asia): d0 = signo del retorno del día cerrado.
- **E** días de datos macro: **no hay calendario gratuito y automático verificado sin clave/descarga manual** → se descarta el
  calendario. Proxy sin calendario (reacción en horarios típicos de publicación):
  **E1** 08:30 New York laborables: si |r(08:30-08:35)| ≥ 2·sigma_5 → d0 = signo de la reacción, entrada 08:35.
  **E2** 14:00 New York laborables (FOMC y otros), misma regla.
- **F1** hueco CME (proxy con Binance): ln(precio en la reapertura dom 18:00 NY / precio al cierre vie 17:00 NY). d0 = contra el hueco
  (cierre del hueco), entrada en la reapertura. n ≈ 52/año: no puede llegar a n ≥ 100 en el holdout (se reporta igual).

## Criterio
Desarrollo (WF 2022-01..2026-05), prueba pasa si: BTC exp neta > 0 con p_boot < 0.00179, evento − control > 0 con p < 0.00179,
exp neta > 0 en ≥ 3 de 5 periodos WF; ETH (réplica) exp neta > 0 con p < 0.05. Holdout (una vez): pasa si n_BTC ≥ 100, exp neta > 0
con p < 0.05/(nº pruebas llevadas), ETH exp neta > 0. Solo entonces se implementa en `btcintel/eventos.py` con `usar=false`.
Se reporta n por año de cada variante.

## Fijación de umbrales [conteo] (2026-12-10, `eventos_bt conteo`, solo recuentos BTC sin solape H=15; sin retornos)
| rejilla | 2021 | 2022 | 2023 | 2024 | 2025 | mediana | elegido |
|---|---|---|---|---|---|---|---|
| A k5=4 / 5 / 6 | 828 / 382 / 206 | 1094 / 580 / 335 | 957 / 534 / 332 | 708 / 314 / 153 | 664 / 305 / 163 | 828 / 382 / 206 | **k5 = 5** |
| A4 k1=6 / 8 | 421 / 149 | 582 / 284 | 571 / 291 | 312 / 116 | 304 / 120 | 421 / 149 | **k1 = 6** |
| B1 x=1 / 1.5 / 2 % | 522 / 296 / 171 | (OI 13 %) | 489 / 294 / 192 | 254 / 111 / 57 | 103 / 41 / 19 | 372 / 203 / 114 | **x = 1.5 %** |
Cobertura OI por año: 0.99 / 0.13 / 1.00 / 1.00 / 1.00 (2022 excluido de la mediana de B1). Aviso a priori: B1 tiene ~41 eventos en
2025, así que casi seguro no llegará a n ≥ 100 en el holdout (se mantiene el umbral pre-registrado).

## Resultados desarrollo (corrida única 2026-12-10, `python3 -m btcintel.research.eventos_bt dev`, ~8 s; `data/eventos_dev.json`)
WF 2022-01..2026-05. neto = media por operación tras 0.12 %; p = bootstrap semanas (H0 neto <= 0); ctrl = evento − control emparejado
(hora ±90 min, sigma ×0.8-1.25, misma d); per+ = periodos WF con neto > 0 (de 5). alpha Bonferroni 0.00179.
| Prueba | BTC n | bruto % | neto % | p | ctrl % (p) | per+ | ETH n | neto % | p |
|---|---|---|---|---|---|---|---|---|---|
| A1 5m ≥5σ · 15 / 60 | 1896 / 1822 | +0.007 / −0.007 | −0.113 / −0.127 | 1.0 / 1.0 | +0.013 (.20) / +0.005 (.41) | 0 / 0 | 1989 / 1929 | −0.105 / −0.148 | 1.0 |
| A2 + volumen alto | 1084 / 1055 | +0.023 / −0.016 | −0.097 / −0.136 | 1.0 | +0.036 (.065) / −0.013 | 1 / 1 | 1163 / 1123 | −0.101 / −0.140 | 1.0 |
| A3 + mecha rechazo | 133 / 123 | +0.043 / −0.048 | −0.077 / −0.168 | .96 / 1.0 | +0.014 / −0.076 | 1 / 0 | 179 / 172 | −0.245 / −0.101 | 1.0 / .90 |
| A4 1m ≥6σ | 1963 / 1882 | −0.022 / +0.005 | −0.142 / −0.115 | 1.0 | −0.007 / −0.001 | 0 / 0 | 2082 / 2012 | −0.110 / −0.120 | 1.0 |
| B1 OI −1.5 %/15m + 2σ | 508 / 475 | −0.018 / −0.041 | −0.138 / −0.161 | 1.0 | −0.036 / −0.126 | 0 / 1 | 503 / 486 | −0.072 / −0.094 | .98 / .95 |
| C1 barrido máx/mín día previo | 1192 / 1184 | +0.002 / −0.020 | −0.118 / −0.140 | 1.0 | +0.011 / −0.022 | 0 / 0 | 1189 / 1179 | −0.123 / −0.132 | 1.0 |
| C2 barrido sesión Asia | 1693 / 1681 | +0.015 / −0.001 | −0.105 / −0.121 | 1.0 | +0.014 (.078) / −0.010 | 0 / 0 | 1671 / 1658 | −0.112 / −0.125 | 1.0 |
| D1 apertura EE. UU. (drive 15m) | 1150 / 1150 | +0.009 / −0.003 | −0.111 / −0.123 | 1.0 | +0.008 / −0.018 | 0 / 0 | 1149 / 1149 | −0.083 / −0.108 | 1.0 |
| D2 apertura Londres | 1149 / 1149 | +0.006 / +0.004 | −0.114 / −0.116 | 1.0 | +0.008 / +0.017 | 0 / 0 | 1150 / 1150 | −0.144 / −0.109 | 1.0 |
| D3 cierre vela 4h | 9671 / 9671 | +0.004 / +0.002 | −0.116 / −0.118 | 1.0 | +0.003 / +0.002 | 0 / 0 | 9669 / 9669 | −0.116 / −0.111 | 1.0 |
| D4 cierre diario 00 UTC | 1612 / 1612 | +0.019 / −0.026 | −0.102 / −0.146 | 1.0 | **+0.023 (.0010)** / −0.033 | 0 / 0 | 1612 / 1612 | −0.112 / −0.134 | 1.0 |
| E1 reacción 08:30 NY ≥2σ | 139 / 139 | −0.005 / −0.014 | −0.125 / −0.134 | 1.0 | −0.002 / −0.055 | 0 / 1 | 148 / 148 | −0.139 / −0.129 | 1.0 |
| E2 reacción 14:00 NY ≥2σ | 49 / 49 | −0.067 / −0.065 | −0.187 / −0.185 | .99 / .95 | −0.096 / −0.093 | 0 / 0 | 48 / 48 | −0.031 / −0.126 | .65 / .83 |
| F1 hueco CME (cierre del hueco) | 231 / 231 | +0.076 / **+0.153** | −0.044 / **+0.033** | .92 / .24 | +0.061 (.024) / +0.151 (.0018) | 2 / 4 | 231 / 231 | −0.110 / −0.129 | .99 / .98 |
n por año (BTC, entradas): A1-15 580/534/314/305/163 (2022..2026-05); A4 582/571/312/304/194; B1 39/294/111/41/23; C1 ~260-290/año;
C2 ~380-400; D1/D2 ~260; D3 ~2190; D4 365; E1 36-48; E2 13-17; F1 52. Detalle por periodo (signo WF y neto) en el JSON.

## Veredicto: NEGATIVO (0 de 28 pruebas pasan desarrollo) → holdout 2026-06..11 NO abierto, nada en `btcintel/eventos.py`
- Ninguna prueba tiene neto > 0 con p < 0.00179; 27 de 28 tienen neto < 0 en BTC. El bruto en la dirección elegida walk-forward queda
  entre −0.07 % y +0.08 % (salvo F1-60, +0.15 %) frente a 0.12 % de costo: los eventos raros mueven más el precio, pero no en una
  dirección predecible desde la historia previa. La dirección óptima cambia de un año a otro (A1, A2, A4, D3, D4 alternan
  continuación/reversión): señal de que no hay efecto estable.
- Único p de control < alpha: D4-15 (+0.023 % frente al control, p 0.0010) — real pero 5× menor que el costo y con neto −0.10 %.
- F1-60 (hueco CME, BTC): neto +0.033 %, p 0.24, 4/5 periodos positivos, ctrl +0.15 % (p 0.0018, justo por encima de alpha); ETH no replica
  (−0.13 %) y n = 52/año → ~26 en el holdout (< 100, inaceptable por regla). Queda como hipótesis para un pre-registro nuevo con
  más horizonte (24-72 h, el "cierre del hueco" clásico) y otros pares, sin tocar este holdout para elegirla.
- Macro (e): sin calendario gratis/automático; el proxy por reacción a 08:30/14:00 NY tampoco tiene ventaja (n bajo, neto < 0).
- Limitaciones: entrada taker al open siguiente sin slippage extra (en eventos violentos el real sería peor → refuerza el negativo);
  OI de Binance con huecos en 2022; sigma del HAR de primer_paso con coeficientes ajustados hasta 2025-11 (solo escala).
