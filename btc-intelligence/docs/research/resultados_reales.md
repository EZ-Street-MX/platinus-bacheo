# Resultados con datos reales (Binance USD-M BTCUSDT 1m, 2025-12 → 2026-11, 365 días)

Fuente: data.binance.vision (zips mensuales oficiales), descargados 2026-12-09. Arnés `btcintel/research`
(triple barrera, costo 0.06 %/lado, walk-forward mensual, control de dirección aleatoria, Bonferroni).

| Candidato | n | trades/sem | exp R neta | p vs azar | exp R OOS (WF) | ¿significativo? |
|---|---|---|---|---|---|---|
| A tendencia 4h + retroceso 1h | 258 | 5.4 | −0.16 | 0.65 | −0.12 | no |
| B ruptura 24 h tras compresión | 194 | 4.1 | −0.11 | 0.19 | −0.20 | no |
| C reversión VAH/VAL + CVD | 245 | 5.1 | −0.28 | 0.90 | −0.29 | no |
| D setup actual (setup.py + sesgo) | 223 | 4.7 | −0.04 | 0.12 | −0.25 (5/9 meses +) | no |
| E D + confirmación de flujo (delta aprox. con taker_buy de klines) | 124 | 2.6 | −0.11 | 0.63 | −0.33 | no |
| F D + absorción | 0 | — | — | — | — | sin trades (revisar) |

Referencias: "siempre long" −0.23 R; dirección aleatoria −0.13 R (p95 +0.003).

**Conclusión:** ningún método tiene expectativa neta positiva tras costos ni supera al azar con significancia.
D es el menos malo (mejor que azar y que "siempre long", pero p=0.12 y OOS −0.25 R). No hay base para
activar flags ni publicar probabilidades. Resultado negativo registrado; siguiente paso: variantes con menos
costo (entradas límite), objetivos más amplios y filtro de régimen, validadas en este mismo arnés.
