# Entrenamiento en 1m/5m — PRE-REGISTRO (escrito antes de correr)

Datos: klines 1m Binance USD-M BTCUSDT (primario) y ETHUSDT (réplica), 2020-12..2026-11 (taker_buy incluido = delta real).
Código: `btcintel/ml/corto.py`; reproducir: `python3 -m btcintel.ml.corto` (<20 min, 4 CPU). Tests: `tests/test_ml_corto.py`.

## Diseño (fijo; no se cambia tras ver resultados)
- Orígenes: un cierre de vela 1m cada 5 min (minuto UTC % 5 == 4). Entrada al open del 1m siguiente, salida al close del minuto i+h (h = 5 o 15).
- Features causales al cierre de i: retornos log 1/3/5/10/30 m; delta/volumen 1, 5, 15 m; pendiente CVD 15 m; desequilibrio taker 5 m;
  volatilidad realizada 15 y 60 m; volumen relativo (5 m vs media 1 día); distancia a VWAP de la sesión UTC (en sigma60); hora UTC (sin/cos).
- Walk-forward anual purgado: test = año Y (2022..2026), train = todo lo anterior, recortando los últimos (h + 1440 min) antes del test (purga + embargo 1 día).
- Modelos A: logística L2 (lambda=100 fijo) y gradient boosting propio en numpy (60 rondas, profundidad 2, lr 0.1, 24 bins, train submuestreado 1 de cada 2 orígenes).

## Objetivo A (dirección) — 4 configuraciones primarias (h in {5,15} x {logística, GBM}) en BTC; Bonferroni alpha = 0.05/4 = 0.0125
- Métrica: AUC OOS por año. Operación: solo si |p-0.5| > umbral = percentil 95 de |p-0.5| en el TRAIN (se opera ~5 % de orígenes); h=15 sin solapar (stride 15 m).
- Costos por vuelta completa: taker 0.10 % (0.05 %/lado); maker 0.04 % (0.02 %/lado, asumiendo fill, optimista). Exp neta = media(signo*ret) − costo.
- p-valor por permutación (1000, mezclando p dentro del año de test) del AUC y de la exp bruta.
- PASA solo si: AUC > 0.53 en TODOS los años OOS, exp neta > 0 (taker o maker) agregada OOS, y p_perm < 0.0125. ETH es réplica (no cuenta para Bonferroni).
  Un AUC ~0.50-0.52 o exp neta <= 0 = NEGATIVO y se declara así.

## Objetivo B (volatilidad/recorrido) — ridge sobre log-features (2 configuraciones: h in {5,15}), alpha = 0.025
- Objetivo: log(rango high-low de los h minutos siguientes / precio de entrada) y log|retorno a h|.
- Features: log rv15, rv60, rv1440, log vol rel, log |r5|, |r30|, rango 15 m previo, hora (sin/cos y dummies de hora UTC).
- Métrica: R² OOS por año contra (b0) media de train y (b1) naive HAR de una sola variable (log rv60 reescalado en train). Pasa si R² vs b0 > 0.05 en todos los años y supera a b1.
- Semáforo: y = rango(h=15) >= 0.20 % (2 vueltas taker); AUC OOS y tasa de acierto en terciles de predicción (alto vs bajo).

## Resultados (corrida única, `data/ml_corto_report.json`, fuera de git; 3.15 M velas 1m por símbolo, 0 huecos; ~25 min con 1000 permutaciones)
### A — dirección: NO PASA (señal estadística real pero minúscula frente al costo)
| BTC | AUC 2022/23/24/25/26 | n op. | exp bruta | neta taker | neta maker | p_perm |
|---|---|---|---|---|---|---|
| h5 logística | .539/.540/.524/.521/.527 | 19366 | +0.009 % | −0.091 % | −0.031 % | 0.001 |
| h5 GBM | .542/.545/.525/.521/.531 | 19202 | +0.012 % | −0.088 % | −0.028 % | 0.001 |
| h15 logística | .532/.547/.530/.526/.535 | 7957 | +0.014 % | −0.086 % | −0.026 % | 0.004 |
| h15 GBM | .534/.551/.532/.527/.538 | 9352 | +0.011 % | −0.089 % | −0.029 % | 0.002 |
- Las 4 configuraciones fallan el criterio (AUC>0.53 en todos los años: falla en 2024-2025; exp neta>0: falla en todas). El AUC es distinto de 0.5 (p_perm 0.001), es decir
  hay algo de estructura (probable microestructura: reversión/continuación del último delta 1-5 m), pero la ventaja bruta es ~0.01 % por operación, 4-10x menor que el costo
  maker (0.04 %) y ~10x menor que el taker (0.10 %). Incluso con 0 comisiones el edge sería ≈ 1 pb. ETH replica (AUC .525-.55; exp bruta 0.003-0.008 %, p_perm 0.09-0.33).
- Declinó con los años (AUC 2022-23 ≈ .54, 2024-26 ≈ .52-.53). Umbral elegido en train (percentil 95); no se ajustó nada tras ver resultados.
- Limitaciones: fills a open[i+1] sin slippage extra (optimista); maker asume fill; sin funding; stride 5 m. Nada de esto altera la conclusión (negativa).
### B — volatilidad/recorrido: PASA (predecible, estable)
- R² OOS del log-rango (ridge, vs media de train): BTC h5 0.60-0.77, h15 0.59-0.77 (todos los años); ETH 0.53-0.80. Mejora sobre el HAR de una variable (log rv60): +0.09 a +0.16 de R².
  Para log|ret| el R² es 0.15-0.42 (mejora sobre b1 solo +0.01-0.03: marginal). Criterio pre-registrado cumplido para el rango (R²>0.05 todos los años y > b1).
- Semáforo (rango de 15 m >= 0.20 %, 2 vueltas taker) en la investigación por años (`run_B`, modelo sin calibrar): AUC OOS 0.87-0.92. CORRECCIÓN (auditoría 2026-12-09): el modelo desplegado
  (`validated/semaforo.json`, umbral 0.25 %, 12 m, ventana OOS 2026-09-01..11-30) trae AUC 0.859 (BTC) / 0.854 (ETH); NO "0.87-0.92 con umbral 0.20 %". Ese AUC y las tasas verde/ámbar/rojo estaban
  medidos con la isotónica ajustada sobre la misma ventana (in-sample). Con cortes mensuales fuera de tiempo el AUC reportado era optimista ~0.02 (hasta 0.05).
  Protocolo corregido (`ml/corto.semaforo`): ajuste | bloque de isotónica | bloque de evaluación disjuntos; `mf` usa su propia isotónica; se reporta la baseline de una sola feature (lrv60).
  Reproducción (datos hasta 2026-11-30, 12 m, evaluación 2026-10-16..11-30, n=12 958): BTC AUC 0.875 vs lrv60 0.861 (lift +0.014); ETH 0.862 vs 0.849 (+0.013). Auditoría con el protocolo anterior:
  0.860 vs 0.846. Conclusión: el modelo aporta ~+0.013 AUC sobre mirar solo la volatilidad de 60 min; casi todo el AUC es persistencia de volatilidad. Brier calibrado (limpio) BTC 0.145, ETH 0.139;
  tasas reales BTC verde 0.96 / ámbar 0.71 / rojo 0.24. Estas cifras NO sustituyen a validated/semaforo.json (no se reinstaló: el guard `_no_empeora` y la comparación de protocolos lo impiden).
  Nota: la base varía por año (régimen de volatilidad), el semáforo debe compararse con el umbral en %, no con la tasa media.
### Cómo usar B en Analizar (no cableado)
Semáforo "¿hay recorrido para cubrir comisiones ahora?": con las velas 1m cerradas, calcular las 8 features de `feats_B` y el modelo ridge/logística entrenado en los últimos años
(rolling anual, reentrenar mensual); mostrar P(rango 15 m >= 2·costo_ida_vuelta+margen) y un rango esperado en %. Verde >= 0.8, ámbar 0.5-0.8, rojo < 0.5 (calibrar el corte con
`semaforo` OOS). Es filtro de "cuándo operar" (no dice dirección): rojo = no vale la pena pagar comisiones, y sirve de apoyo para dimensionar stops/objetivos por rango esperado.
