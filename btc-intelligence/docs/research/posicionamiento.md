# Sesgo de posicionamiento en derivados (pre-registro escrito ANTES de correr; 2026-12-09)

Hipótesis: el posicionamiento extremo en futuros perpetuos (funding, open interest, top traders) predice retorno a 1-3 días
(reversión si hay apilamiento unilateral; continuación si el OI se expande con la tendencia). La dirección por precio/flujo no
mostró ventaja (confirmacion/variantes/entrenamiento/niveles.md); esta es una fuente de información distinta.

## Datos (gratuitos, oficiales)
`scripts/descargar_metrics.py`: data.binance.vision USD-M, BTCUSDT y ETHUSDT, 2020-12..2026-12 (fundingRate mensual; metrics diarios
cada 5 min: sum_open_interest, sum_toptrader_long_short_ratio, sum_taker_long_short_vol_ratio...). CHECKSUM sha256 verificado,
guardado en `data/hist/posicionamiento/*.npz` (fuera de git), zips borrados. Precio: open de la vela 1m de las 00:00 UTC (klines 1m ya
descargados).

## Diseño (fijo; no se reoptimiza nada tras ver resultados)
- Decisión una vez al día a las 00:00 UTC (cierre 1d; el cierre 8h se omite para respetar el tope de 6 pruebas). Entrada al open 00:00.
- Sin look-ahead: funding = último liquidado con calc_time <= t; metrics = última fila con timestamp <= t-5 min; z-score/percentiles solo
  con las 90 observaciones previas (30 d de funding de 8 h; 90 días de valores diarios). Requiere >= 60 observaciones previas.
- Señales y dirección FIJADAS a priori (no se prueba la opuesta):
  - S1 funding: z(funding, 90 obs previas) >= +2 -> corto; <= -2 -> largo (contraria, mercado apilado).
  - S2 OI: dOI24h en percentil >= 80 de los 90 días previos -> posición = signo del retorno 24h (continuación: OI se expande con la tendencia).
  - S3 top traders: sum_toptrader_long_short_ratio en percentil >= 90 -> corto; <= 10 -> largo (contraria), percentiles vs 90 días previos.
- Horizontes: 24 h y 72 h. Pruebas = {S1,S2,S3} x {24h,72h} = **6**. alpha = 0.05/6 = **0.0083** (unilateral, H0: exp neta <= 0).
- Costos: 0.05 %/lado (0.10 % ida y vuelta por operación) + funding real pagado (suma de tasas liquidadas en (t, t+h]; largo paga si > 0).
- Cada día con señal es una operación (las de 72 h se solapan; por eso el p usa permutación circular, que conserva la autocorrelación).
- Métricas por activo: n, exp neta por operación (%), Sharpe (serie diaria de pnl = neto/h, 0 los días sin señal, x sqrt(365)),
  IC 95 % bootstrap de bloques (bloque 10 días), p por permutación circular de la serie de posiciones (2000 desplazamientos >= 30 d),
  por año, mitad 1 vs mitad 2 del periodo (walk-forward: umbrales ya son solo con pasado; no hay parámetros ajustados).
- p de la prueba = max(p_BTC, p_ETH) (debe pasar en ambos activos).
- **Criterio de paso** (por prueba): p_BTC y p_ETH < 0.0083, exp neta > 0 en ambos, y exp neta > 0 en la mayoría de los años con n >= 5
  en ambos activos. Si ninguna pasa: sin ventaja demostrada.

## Resultados (corrida 2026-12-09, `python3 -m btcintel.research.positioning`)
Exp neta por operación tras 0.10 % de comisiones y funding real; p = permutación circular (unilateral); alpha = 0.0083.
| Prueba | BTC n / exp / p | ETH n / exp / p | pasa |
|---|---|---|---|
| S1 funding contraria 24h | 148 / -0.14 % / 0.61 | 159 / -0.04 % / 0.46 | no |
| S1 funding contraria 72h | 148 / -1.06 % / 0.98 | 159 / +0.06 % / 0.47 | no |
| S2 OI+tendencia 24h | 352 / -0.18 % / 0.74 | 275 / -0.23 % / 0.72 | no |
| S2 OI+tendencia 72h | 352 / -0.01 % / 0.42 | 273 / -0.49 % / 0.84 | no |
| S3 top traders contraria 24h | 643 / -0.05 % / 0.38 | 556 / +0.01 % / 0.28 | no |
| S3 top traders contraria 72h | 643 / +0.03 % / 0.38 | 556 / +0.02 % / 0.44 | no |
Detalle por año, IC95 y Sharpe: salida del comando. Ninguna prueba se acerca a alpha (mejor p = 0.28); los signos por año son mixtos y los
IC95 incluyen 0 (S1 72h BTC: IC95 estrictamente negativo, -2.05..-0.18 %).

## Limitaciones de datos
- Los `metrics` oficiales de Binance tienen huecos: BTC casi sin datos en 2020 y 2022 (13k filas de ~105k/año), ETH 1834/2200 días; S2/S3 no
  tienen operaciones en esos años. Filas con OI = 0 se tratan como inválidas (limpieza decidida antes de ver el resultado final; cambió n de S2 en 1).
- Percentiles/umbrales (|z|>=2, p80, p90/p10) y ventana 90 d fijados a priori; no se exploraron alternativas (no se re-corrió con otros valores).
- Entrada al open 00:00 UTC sin slippage adicional; las operaciones de 72 h se solapan (el p por permutación lo respeta, n efectivo menor).
- Sin cobertura: cierre 8h, long/short de cuentas, taker ratio (omitidos por el tope de 6 pruebas).

## Conclusión
**Sin ventaja demostrada** del posicionamiento (funding extremo, expansión de OI, top traders) a 24/72 h en BTC ni ETH, 2020-12..2026-12, tras
costos y funding. Resultado negativo: no se expone como "sesgo de posicionamiento" en la app. Si se retomara, lo mínimo sería probar otra
familia de señales distinta (no ajustar umbrales sobre estos datos, que ya se usaron) en un holdout nuevo; con la política de datos actual
(solo gratuitos), el historial de `metrics` completo no existe antes de 2023, lo que limita la potencia estadística.
