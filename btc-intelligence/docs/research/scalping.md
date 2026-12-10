# Modo scalping de "Analizar ahora" (2026-12-10)

## Problema
El usuario opera 1m/5m (minutos). El plan de `analizar.py` estaba pensado a ~1 h (stop 1-3 ATR 5m, objetivos en zonas lejanas,
caduca a 4 h): en 15-30 min casi nunca se toca nada. No hay ventaja direccional comprobada (`confirmacion.md`), así que el cambio
es de **coherencia con el horizonte y de honestidad** (cifras medidas de qué tan seguido acierta), no de predicción.

## Pre-registro (escrito ANTES de correr; código `btcintel/research/scalping_bt.py`)
- Datos: klines 1m BTCUSDT (data.binance.vision) 2025-01..2026-11, un origen cada 15 min. Entradas reconstruidas como en
  `guarda_impulso.md` (sesgo 1h real, flujo con taker_buy de klines, zonas micro 1m/5m, ATR 5m, sigma 15/60 min de
  `primer_paso.sigma_horizonte`, velas para la guarda). Planes con el código real `analizar.analizar` (guarda activa en ambos modos).
- Variantes: **h240** = plan "hora" (previo) con su vida real de 4 h; **h30** = mismos niveles juzgados a 30 min (lo que vive quien
  opera rápido); **scalp** = modo nuevo, vida 30 min. Sufijo `ob` = obedece "NO ENTRES" (hora: `vale == "no"`, R:R neto < 0.8, que
  la web ya muestra como NO ENTRES; scalp: R:R neto < 1).
- Resolución por primer toque: salida completa en obj. 1; stop si ambos caen en la misma vela 1m; límite: en la vela del fill solo
  cuenta el stop; condicional: entra al cierre 1m que cruza el trigger y el primer lado activado cancela el otro; sin tocar nada en
  la vida -> caduca y cierra a mercado. Costos 12 bps ida y vuelta (0.06 %/lado taker) en todas las variantes.
- Rejilla scalp: objetivo máx. k ∈ {1, 1.5, 2, 2.5} σ15; colchón del stop ∈ {0.1, 0.25, 0.5} σ15; riesgo mínimo ∈ {0.3, 0.5} σ15
  (stop máx. 2 σ15, respaldo 1 σ15, objetivo mín. max(0.3 σ15, 1.5 × costo)).
- Elección SOLO con train (< 2026-06-01): máxima expectativa neta en R por operación entre combinaciones con >= 2000 operaciones.
  Test (>= 2026-06-01) solo confirma.
- Métrica principal: **R neta por origen** (pulsar el botón y obedecer; sin operación = 0), como en `guarda_impulso.md`.
  Diferencia scalp − h30ob y scalp − h240ob con IC95 por bootstrap de bloques de 1 día (2000). **Se acepta el modo scalping si el
  IC95 de la diferencia frente a h240ob (plan previo obedecido) en test no queda entero bajo 0.** Se reportan además R por operación
  y % del nocional (por origen y por operación), % obj. 1 antes que stop, % stop, % caduca (incluye no activados), mediana de
  minutos desde el análisis hasta stop/obj. 1.
- `historial_scalp` (lo que ve el usuario) = cifras del periodo de test del modo elegido, sobre planes con instrucción de entrar.

## Resultados (corrida 2026-12-10; `python3 -m btcintel.research.scalping_bt 2025-01 2026-11 15`, ~15 min; `informe()`)
67,065 orígenes (train 49,536 < 2026-06-01; test 17,529). Rejilla en train (24 combinaciones): cuanto más lejos el objetivo, más
planes pasan el filtro de costos pero menos tocan (k=1: ~0.5 % de planes, obj. 25 %; k=2.5: 18 %, obj. 8 %); todas con exp R/op.
entre −0.24 y −0.45. **Elegida** (máx. exp R/op. con >= 2000 ops.): k = 2 σ15, colchón 0.5 σ15, riesgo mín. 0.3 σ15 (con colchón
0.5 el mínimo no actúa).

| Periodo | Variante | Planes con entrada (% NO ENTRES) | Obj. 1 antes que stop | Stop | Caduca (de ello no activado) | Exp R/op. | Exp %/op. | R/origen | Mediana min |
|---|---|---|---|---|---|---|---|---|---|
| train | h240 (todas) | 49,536 (0) | 34.1 % | 53.9 % | 12.0 % (4.8) | −0.330 | −0.125 | −0.314 | 47 |
| train | h240ob | 9,966 (79.9) | 27.2 % | 60.9 % | 11.8 % (5.1) | −0.325 | −0.130 | −0.062 | 41 |
| train | h30ob | 10,650 (78.5) | 9.4 % | 27.7 % | 62.8 % (21.8) | −0.310 | −0.125 | −0.052 | 17 |
| train | **scalp** | 2,875 (94.2) | 11.5 % | 35.1 % | 53.5 % (16.7) | −0.333 | −0.131 | −0.016 | 19 |
| test | h240 (todas) | 17,529 (0) | 34.6 % | 50.4 % | 15.0 % (5.1) | −0.304 | −0.115 | −0.289 | 50 |
| test | h240ob | 3,081 (82.4) | 26.0 % | 58.8 % | 15.2 % (6.5) | −0.329 | −0.133 | −0.054 | 42 |
| test | h30 (todas) | 17,529 (0) | 11.2 % | 21.0 % | 67.8 % (17.8) | −0.320 | −0.121 | −0.263 | 18 |
| test | h30ob | 3,398 (80.6) | 8.3 % | 25.6 % | 66.2 % (26.3) | −0.317 | −0.128 | −0.045 | 17.5 |
| test | **scalp** | 940 (94.6) | **13.0 %** | 33.4 % | 53.6 % (17.2) | **−0.316** | −0.111 | −0.014 | 19 |
| test | scalp sin obedecer | 17,529 (0) | 20.3 % | 29.9 % | 49.8 % (17.8) | −0.401 | −0.120 | −0.330 | 17 |

Diferencias scalp − referencia, IC95 bootstrap bloques 1 día (2000):
| Periodo | vs | R/origen | R/op. | %/origen | %/op. |
|---|---|---|---|---|---|
| train | h240ob | +0.046 [+0.041, +0.051] | −0.009 [−0.049, +0.032] | +0.018 [+0.016, +0.021] | −0.001 [−0.018, +0.015] |
| test | h240ob | **+0.040 [+0.032, +0.048]** | +0.013 [−0.046, +0.072] | +0.017 [+0.013, +0.021] | +0.022 [−0.004, +0.046] |
| test | h30ob | +0.031 [+0.026, +0.036] | +0.001 [−0.051, +0.050] | +0.013 [+0.011, +0.016] | +0.017 [−0.005, +0.038] |

## Decisión
- **Se acepta** (criterio pre-registrado: IC95 de R/origen frente a h240ob en test no queda bajo 0; queda entero sobre 0).
  La mejora por origen viene de **operar menos** (NO ENTRES en ~95 % de los momentos), no de acertar más: por operación no hay
  diferencia significativa (−0.32 R en ambos) y la expectativa sigue **negativa** (~−0.11 a −0.13 % del nocional por operación,
  casi exactamente los costos de 0.12 %: sin ventaja direccional, el precio gana/pierde lo mismo y las comisiones deciden).
- Lo que cambia para el usuario: un plan rápido toca obj. 1 en ~13 % de los casos (vs 8 % del plan "hora" juzgado a 30 min) y se
  resuelve o caduca en 30 min (mediana 19 min hasta tocar algo); el plan "hora" necesitaba ~42-50 min y 4 h de vida.
- Con 0.12 % ida y vuelta, la condición R:R neto >= 1 dentro del rango de 15 min se cumple pocas veces: el plan dice NO ENTRES
  la mayor parte del tiempo. Es la cifra honesta. Bajar costos (órdenes límite maker ~0.02 %/lado) cambiaría esto; no se probó.
- `HISTORIAL_SCALP` en `analizar.py` = fila "test scalp" (13.0 / 33.4 / 53.6 %, −0.316 R, n 940, 2026 jun-nov). La web lo muestra
  como "tocaron el objetivo 1 de cada 10 veces; el resto, stop o nada (en promedio pierden tras comisiones)".
- Limitaciones: sin nivel clave ni footprint/ballenas en la reconstrucción (como guarda_impulso); HAR de sigma15 ajustado hasta
  2025-11 (2025 es dentro de muestra para el modelo de volatilidad, no para la elección); un solo símbolo (BTC); orígenes
  solapados (cada 15 min, vida 30 min).

## Guía con posición abierta (petición del usuario 2026-12-10; sin medición propia)
Si hay posición real (`engine._posicion_abierta`, cuenta de solo lectura), "Analizar" no da plan nuevo sino `guia_posicion`:
salir ya (guarda de impulso en contra del lado, o piso/techo recién roto estando en pérdida) / poner o mover stop detrás de la zona
micro 1m más cercana a favor (+0.5 σ15, solo si ajusta y queda a >= 0.3 σ15) / tomar ganancia en la zona por delante dentro de
2 σ15 (si no, el borde de ese rango) / mantener. Menciona una marca de `snapshot["cambio"]` en contra de <= 30 min (no validada).
Usa los mismos parámetros del modo scalping; **no tiene backtest propio** (pendiente: medir "salir ya" vs mantener hasta stop).
