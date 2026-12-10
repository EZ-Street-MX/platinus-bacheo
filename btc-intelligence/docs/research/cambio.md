# Marcas de "posible cambio" (giro) en 1m — PRE-REGISTRO (escrito el 2026-12-10 ANTES de ver ningún resultado)

Pedido del usuario (trader 1m): "algo que me marque el gráfico de que aquí puede haber un cambio". Contexto honesto: la dirección
no tiene ventaja comprobada (direccion_eventos.md 0/28, direccion_micro.md 0/18, niveles.md rebote ≈ 49 %, trendlines.md negativo,
entrenamiento_corto.md edge bruto ~0.01 %). Lo nuevo aquí: seis patrones clásicos de giro que NO se habían probado (SAR, divergencia
RSI, mecha en nivel semanal, clímax de volumen, CHoCH, confluencia). A3 (mecha tras movimiento ≥ 5σ) ya dio negativo y no se repite.
Código: detectores `btcintel/cambio.py` (los MISMOS en vivo y en la prueba); prueba `btcintel/research/cambio_bt.py`
(`python3 -m btcintel.research.cambio_bt dev|final`). Solo numpy.

## Datos
Klines 1m Binance USD-M BTCUSDT (primario) y ETHUSDT (réplica), 2020-12-01..2026-11-30 (`.cache/corto_*.npz`, contiguas).
Desarrollo (walk-forward): periodos 2022, 2023, 2024, 2025, 2026-01..05 (2021 = calentamiento). **Holdout: 2026-06-01..2026-11-30**,
se abre una sola vez y solo para las señales que pasen desarrollo. Aviso: ese tramo ya se usó en niveles_v2.md (otra pregunta);
ninguna señal ni parámetro de aquí se eligió mirándolo.

## Señales (velas 1m CERRADAS; señal al cierre de la vela i; parámetros fijos a priori, sin barrido)
Pivote: máximo (mínimo) estricto frente a las 3 velas previas y ≥ (≤) las 3 siguientes; se conoce al cierre de j+3.
Mediana60(x) = mediana de x en las 60 velas previas (sin incluir i). sigma = sigma_15 (abajo). Lado: techo (giro bajista) / piso.
- **a SAR**: giro del Parabolic SAR (0.02/0.2), mismo algoritmo que `web/app.js calcSar`. Alcista→bajista = techo.
- **b Divergencia RSI(14)** (Wilder): pivote máximo j2 con h[j2] > h[j1] (pivote máximo previo, 5 ≤ j2−j1 ≤ 60), RSI[j2] < RSI[j1]
  y RSI[j1] ≥ 60 → techo al cierre de j2+3. Espejo con mínimos y RSI[j1] ≤ 40 → piso.
- **c Mecha de rechazo en nivel**: mecha superior ≥ 60 % del rango, rango ≥ Mediana60(rango), volumen ≥ 2·Mediana60(vol),
  h ≥ N − 0.1·sigma·c y c < N para algún nivel N → techo (espejo → piso). N (prueba) = máx/mín de la semana UTC en curso
  (antes de i) y de la semana anterior. En vivo además N = `contexto.nivel_clave` (no reconstruible offline: depende del flujo;
  su etiqueta lo dice).
- **d Clímax de volumen**: vol ≥ 3·Mediana60(vol) y rango ≥ 2·Mediana60(rango). Vela verde → techo, roja → piso.
- **e CHoCH**: con los dos últimos pivotes confirmados subiendo (máximos y mínimos crecientes), primer cierre por debajo del último
  pivote mínimo → techo (una vez por pivote). Espejo → piso.
- **f Confluencia**: ≥ 2 tipos distintos de a-e con el mismo lado en las velas i−2..i (≤ 3 velas).
Deduplicado: un tipo no se repite con el mismo lado en 3 velas.

## Medida (fija)
- sigma = sigma_15 del HAR de `primer_paso` (`har["15"]`, mismo que `primer_paso.sigma_horizonte`), vectorizado
  (`eventos_bt.sigma15_min`, bloque 5m cerrado antes de la vela i+1).
- Barreras desde c_i: arriba c·e^{kσ}, abajo c·e^{−kσ}, **k = 1**, ventana 60 min. Giro = toca primero la barrera del lado del giro
  (techo: abajo). Ambas en la misma vela o ninguna en 60 min → excluido de la tasa (se reporta la fracción).
- Control emparejado por señal: hasta 10 minutos al azar a ±15 días, hora ±90 min, sigma ×[0.8, 1.25], **misma tendencia previa**
  (mismo signo de r15 = ln(c_i/c_{i−15}) y mismo tramo de |r15|/sigma en [0, 0.5, 1, 2, ∞)), fuera de ±2 min de otra señal del mismo
  tipo; resultado medido en la misma dirección de giro. Estadístico: giro(señal) − media(giro control), en puntos.
- Bootstrap por bloques de semanas UTC, B = 5000, p unilateral (H0 dif ≤ 0). **6 pruebas → Bonferroni alpha = 0.05/6 = 0.0083.**
- Operación (informativa): entrada taker open i+1 en la dirección del giro, salida a la primera barrera ±kσ (misma vela = pérdida) o
  close i+60; neto = bruto − 0.12 % ida y vuelta. Se reporta media neta y % de operaciones con neto > 0.

## Criterio
Desarrollo pasa si: BTC dif > 0 con p < 0.0083; dif > 0 en ≥ 4 de 5 periodos WF; ETH dif > 0 con p < 0.05.
Holdout (una vez, m = nº que pasaron): n_BTC ≥ 100, dif > 0 con p < 0.05/m, ETH dif > 0. Solo esas se muestran con su etiqueta
medida del holdout ("tras esta marca el precio giró X de cada 100 veces (al azar: Y)"). La ventaja neta de costos NO es requisito
para mostrar (es una marca visual, no una orden), pero se muestra si es negativa.
**Si ninguna pasa**: se muestra solo f como "marca visual, sin ventaja comprobada" con su cifra de desarrollo; capa apagable.

## Resultados
Desarrollo BTC 2022-01..2026-05 (`btcintel/validated/cambio.json`): **ninguna de las 6 señales pasa** (0/6 con ventaja). La confluencia (f),
la única que se muestra, giró 49.87 % frente a 49.68 % del control emparejado (dif +0.19 pp, p=0.25, n=35 070), neto de costos −0.12 %.
El holdout 2026-06..11 no se abrió (nada pasó desarrollo). En la web: solo f, como "marca visual, sin ventaja comprobada"; capa apagable.
(Resumen anexado por el integrador a partir del JSON generado por la corrida; el agente se detuvo por límite antes de redactarlo.)
