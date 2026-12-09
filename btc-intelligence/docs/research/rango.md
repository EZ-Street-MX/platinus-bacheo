# ¿Se puede predecir el RANGO (max/min futuros) y la prob. de tocar un nivel? (no la dirección)

## Pre-registro (escrito ANTES de correr; código `btcintel/rangecast.py`, validación `btcintel/research/range_bt.py`)
- Datos: klines 1m Binance BTCUSDT y ETHUSDT, 2020-12 a 2026-11. Bloques de 5m (volmodel). Orígenes cada 1 h. Horizontes 1h, 4h, 24h.
- Modelo: HAR-RV (volmodel: log-RV media de 15m/1h/1d) predice F; sigma_h = sqrt(F*h). Cuantiles 10/50/90 y supervivencia de
  U = log(max alto futuro/cierre) y D = -log(min bajo futuro/cierre), normalizados por sigma_h, de la ventana de calibración (25 % final de lo entrenado).
- Walk-forward expansivo: primer test a los 18 meses; reajuste cada 90 días; el entrenamiento excluye orígenes cuyo futuro llega al bloque de test.
- Baseline: misma tubería con sigma = vol histórica 24 h (media de RV de los últimos 288 bloques).
- Métricas: cobertura del intervalo 10-90 % de max y min (nominal 0.80); pinball (q 10/50/90, max y min, en log-precio) vs baseline;
  prob. de toque: niveles a k×sigma_unc (k=0.5,1,1.5,2; arriba y abajo; sigma_unc de entrenamiento, neutral a ambos modelos),
  Brier vs baseline y vs climatología, reliability por deciles y ECE; desglose por año.
- Criterio para MOSTRAR en la app (por símbolo y horizonte): cobertura max y min dentro de 0.80±0.03, pinball < baseline,
  Brier < baseline y ECE <= 0.03, con datos reales. Si falla, `usar=false` y la app no muestra rango ni probabilidades.
- Limitaciones: velas 1m no dan el orden intravela; orígenes solapados (24h); la prob. de toque en la app usa la distancia
  nivel-precio en sigmas (no se valida el "nivel clave" histórico, solo distancias genéricas); el máximo usa highs de 1m.

## Resultados (2026-12-09, BTC y ETH 2020-12..2026-11, walk-forward, ~39.6k orígenes por caso)
- Cobertura 10-90 %: 0.794–0.801 (todas dentro de ±3 pp; por año 0.78–0.82).
- Pinball vs vol histórica 24h: mejora +2.4 % a +5.4 %. Brier de toque: +2.2 % a +5.7 %; ECE 0.001–0.008.
- Gate pasado → `usar=true` en 1h/4h/24h. Mejora modesta. Las probabilidades de toque se validaron para distancias
  en sigmas, no para el nivel clave en sí. Modelo versionado en btcintel/validated/rangecast.json (fallback si no hay data/).
