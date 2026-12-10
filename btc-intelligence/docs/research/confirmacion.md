# Prueba confirmatoria V4 (pre-registro escrito ANTES de correr; 2026-12-09)

Contexto: en `variantes.md` V4 (entrada límite + chandelier) fue la mejor en 2025-12..2026-11 (A +0.13 R, D +0.05 R; sin significancia
tras Bonferroni). Esa elección usó 2026, así que los años previos son un holdout genuino. Esta prueba NO reoptimiza nada.

## Diseño (fijo)
- Config: exactamente `V4_limite_chandelier` de `btcintel/research/variants.py` (límite a 0.3 ATR(1h), expira 120 min, stop 2 ATR,
  chandelier 3 ATR, sin tp, 96 h), costos de `harness.py` (taker+slip 0.06 %, maker 0.02 %). Candidatos A y D sin cambios.
- Datos: Binance USD-M klines 1m, 72 meses (data.binance.vision). BTC: holdout = meses descargados < 2025-12. ETH: todos los meses.
- 4 pruebas: H1 = A/BTC, H2 = D/BTC, H3 = A/ETH, H4 = D/ETH. alpha = 0.05/4 = **0.0125** (unilateral, H0: exp R <= 0).
- Fill realista (principal): el límite solo llena si el precio cruza el límite por >= 1 tick adicional (trade-through; tick BTC 0.1,
  ETH 0.01), llenando al precio límite. Se reporta también toque estricto (cota superior, supuesto previo). Sin selección adversa
  modelada: ambas versiones son optimistas en ese punto.
- Métricas: n, exp R neta, t-stat, p (t normal) y p vs dirección aleatoria (permutación 20000: cada trade se sortea 50/50 entre real y
  su dirección invertida con mismo timing/distancias/límite espejo; si el espejo no llena cuenta 0 R), por año, max DD en R.
- Criterio: una hipótesis "pasa" solo si (fill realista) p_permutación < 0.0125 Y p_t < 0.0125, exp R > 0 y exp R > 0 en la mayoría de
  los años con n >= 10. Recomendar flag solo si pasa alguna; si no, se concluye que no hay ventaja demostrada.

## Resultados (corrida 2026-12-09, `python -m btcintel.research.confirm`; BTC 2020-12..2025-11, ETH 2020-12..2026-11)
Fill realista (trade-through 1 tick). Toque simple (cota superior) casi idéntico (+/-0.001 R). "sin fill" = señales con límite sin ejecutar (~45 %).
| Hip. | n | exp R neta | t | p_t | p_perm | max DD R | años exp>0 | pasa |
|---|---|---|---|---|---|---|---|---|
| H1 A/BTC | 799 | -0.057 | -1.14 | 0.87 | 0.96 | 80.8 | 1/5 | no |
| H2 D/BTC | 792 | -0.026 | -0.51 | 0.69 | 0.84 | 63.3 | 3/5 | no |
| H3 A/ETH | 907 | -0.042 | -0.83 | 0.80 | 0.95 | 100.6 | 3/6 | no |
| H4 D/ETH | 923 | -0.023 | -0.47 | 0.68 | 0.94 | 44.3 | 3/6 | no |

Por año (n, exp R): A/BTC 2021 128/-0.04, 2022 164/-0.11, 2023 184/-0.16, 2024 161/+0.07, 2025 162/-0.02. D/BTC 137/+0.07, 166/-0.16,
170/-0.04, 158/+0.03, 161/+0.00. A/ETH 2021 +0.09, 2022 +0.03, 2023 -0.10, 2024 -0.20, 2025 -0.20, 2026 +0.23. D/ETH -0.17, +0.08, -0.14, +0.06, -0.09, +0.09.

## Conclusión honesta
Ninguna de las 4 hipótesis pasa alpha 0.0125: la expectativa es negativa en las cuatro (-0.02 a -0.06 R, n ~800-900 cada una) y p_perm > 0.8.
El +0.13/+0.05 R de 2025-12..2026-11 era ruido de selección (ganador entre 33 configuraciones). **No hay ventaja demostrada; no recomendar flag.**
Salvedad: el trade-through casi no cambia el resultado porque el supuesto sin selección adversa sigue siendo optimista (resultado real, si
acaso, peor). Max DD en R de 44-100 R con n~900 indica riesgo alto sin edge.
