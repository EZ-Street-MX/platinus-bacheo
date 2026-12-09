# Variantes sobre A, B, D (pre-registro escrito ANTES de correr con datos reales)

Causas probables de la expectativa negativa (resultados_reales.md): (1) costo 0.12 % ida y vuelta frente a stops de 0.3-3 %;
(2) tp fijo 2R recorta las colas de tendencia; (3) se opera también en rango, donde las señales direccionales no tienen ventaja;
(4) demasiados trades por semana (cada uno paga costo).

Variantes (11, definidas en `btcintel/research/variants.py::VARIANTES`, sin ajustar parámetros después de ver resultados):
| Variante | Hipótesis (causa que ataca) |
|---|---|
| V0 | Control: mercado, stop del candidato, tp 2R, 48 h (taker 0.05 % + slip 0.01 %) |
| V1 | (1) Entrada límite a 0.3 ATR(1h) de retroceso, expira a 120 min, tp límite; maker 0.02 % sin slip |
| V2 | (2) Stop 2 ATR, tp 3R, 72 h |
| V3 | (2) Stop inicial 2 ATR + chandelier 3 ATR, sin tp, 96 h |
| V4 | (1)+(2) V3 con entrada límite |
| V5 | (3) V0 + régimen: eficiencia de Kaufman 24 h >= 0.30 y TSMOM 4h y 1d con la dirección |
| V6 | (2)+(3) V3 + régimen |
| V7 | (1)+(2)+(3) V4 + régimen |
| V8 | (4) V6 evaluando solo cada 4 h, stop 3 ATR, trail 4 ATR, 120 h |
| V9 | (4) igual con señales cada 24 h |
| V10 | (3) V5 + excluir 03-07 UTC (baja liquidez, prior, no medido) |

Aplicadas a A, B y D: 33 configuraciones + 3 selectores walk-forward mensual (elige la mejor variante con trades cerrados
antes del mes, >= 15 trades) = **36 pruebas** => alpha Bonferroni = 0.05/36 = 0.00139. Criterio de éxito: p unilateral
< alpha, exp R neta > 0 y n >= 100 (para variante fija además exp > 0 en la 2.a mitad). p por t normal (trades sin solape).
Reglas conservadoras: límite solo llena si el precio cruza; en la vela de fill no se evalúa tp; gaps de stop llenan a la
apertura; stop y tp en la misma vela gana el stop. Supuesto optimista: fill maker sin selección adversa ni slippage.

## Resultados (12 meses reales Binance USD-M BTCUSDT 1m, 2025-12 a 2026-11; corrida 2026-12-09, ~12 s)

Columnas: n trades, exp R neta (tras costos), p unilateral (H0: exp<=0), exp R en la 2.a mitad del periodo (n/a de selección), límites sin fill. V0 reproduce los resultados previos (A −0.13, B −0.09, D −0.02 vs −0.16/−0.11/−0.04; difiere por gaps de stop y tp 2R fijo).

| Cand | Variante | n | exp R neta | p | exp R 2.a mitad | sin fill |
|---|---|---|---|---|---|---|
| A | V0_base_mercado_rr2 | 258 | -0.1344 | 0.935 | -0.111 | 0 |
| A | V1_limite_rr2_tpmaker | 189 | -0.0434 | 0.663 | -0.088 | 80 |
| A | V2_stopATR2_rr3_72h | 161 | -0.0564 | 0.667 | -0.2473 | 0 |
| A | V3_chandelier3_stop2_96h | 199 | 0.0208 | 0.436 | -0.1349 | 0 |
| A | V4_limite_chandelier | 165 | 0.1344 | 0.196 | -0.0499 | 65 |
| A | V5_regimen_rr2 | 1 | 1.7333 | — | 1.7333 | 0 |
| A | V6_regimen_chandelier | 1 | -0.703 | — | -0.703 | 0 |
| A | V7_regimen_limite_chandelier | 0 | — | — | — | 1 |
| A | V8_4h_regimen_chandelier | 0 | — | — | — | 0 |
| A | V9_1d_regimen_chandelier | 0 | — | — | — | 0 |
| A | V10_regimen_horas_rr2 | 1 | 1.7333 | — | 1.7333 | 0 |
| A | **WF mensual (selector)** | 138 | 0.0505 | 0.381 | 6/9 meses + | — |
| B | V0_base_mercado_rr2 | 194 | -0.0889 | 0.806 | -0.0402 | 0 |
| B | V1_limite_rr2_tpmaker | 161 | -0.014 | 0.549 | 0.0838 | 34 |
| B | V2_stopATR2_rr3_72h | 136 | -0.2766 | 0.981 | -0.1886 | 0 |
| B | V3_chandelier3_stop2_96h | 158 | -0.1134 | 0.839 | -0.0166 | 0 |
| B | V4_limite_chandelier | 135 | -0.0301 | 0.602 | 0.1824 | 19 |
| B | V5_regimen_rr2 | 107 | -0.2038 | 0.932 | -0.2998 | 0 |
| B | V6_regimen_chandelier | 84 | -0.1409 | 0.811 | -0.0424 | 0 |
| B | V7_regimen_limite_chandelier | 72 | -0.0992 | 0.742 | -0.2007 | 12 |
| B | V8_4h_regimen_chandelier | 31 | 0.2212 | 0.198 | 0.56 | 0 |
| B | V9_1d_regimen_chandelier | 7 | -0.3959 | — | -0.9065 | 0 |
| B | V10_regimen_horas_rr2 | 94 | -0.2482 | 0.959 | -0.2811 | 0 |
| B | **WF mensual (selector)** | 52 | -0.0485 | 0.6 | 5/10 meses + | — |
| D | V0_base_mercado_rr2 | 223 | -0.022 | 0.593 | -0.1561 | 0 |
| D | V1_limite_rr2_tpmaker | 182 | -0.0972 | 0.834 | -0.2198 | 69 |
| D | V2_stopATR2_rr3_72h | 154 | -0.2072 | 0.952 | -0.4011 | 0 |
| D | V3_chandelier3_stop2_96h | 196 | -0.0218 | 0.573 | -0.0922 | 0 |
| D | V4_limite_chandelier | 172 | 0.0547 | 0.34 | -0.0669 | 63 |
| D | V5_regimen_rr2 | 74 | 0.1207 | 0.23 | -0.1783 | 0 |
| D | V6_regimen_chandelier | 69 | -0.0813 | 0.729 | -0.205 | 0 |
| D | V7_regimen_limite_chandelier | 60 | 0.0709 | 0.328 | -0.0117 | 19 |
| D | V8_4h_regimen_chandelier | 41 | -0.1015 | 0.726 | -0.2141 | 0 |
| D | V9_1d_regimen_chandelier | 7 | -0.2834 | — | -0.5119 | 0 |
| D | V10_regimen_horas_rr2 | 65 | 0.0197 | 0.455 | -0.277 | 0 |
| D | **WF mensual (selector)** | 76 | -0.0899 | 0.72 | 3/9 meses + | — |
## Conclusión honesta
- **36 pruebas** (33 configuraciones + 3 selectores WF), alpha corregido 0.00139. **Ninguna pasa** (el mejor p crudo es 0.196, A-V4, sin corrección).
- Las entradas límite + chandelier (V4) mejoran la expectativa en los tres candidatos frente a V0 (A −0.13 → +0.13, B −0.09 → −0.03,
  D −0.02 → +0.05): coherente con la hipótesis de costos, pero la mejora es de ~0.1 R, p >= 0.2, y la 2.a mitad de A y D vuelve a ser
  negativa (−0.05/−0.07). Además asume fills maker por simple cruce, sin selección adversa (los fills de límite ocurren justo cuando el precio
  va en contra): es el supuesto más optimista del estudio, así que +0.13 R es cota superior, no estimación.
- Selectores walk-forward OOS: A +0.05 (n=138, p=0.38), B −0.05 (n=52), D −0.09 (n=76): sin evidencia.
- El filtro de régimen (ER24h >= 0.30 + TSMOM 4h/1d) elimina casi todas las señales de A (n<=1: A opera retrocesos, que por construcción
  tienen ER bajo; el filtro es incompatible con su lógica) y deja n=31-107 en B/D: demasiado pocos para concluir. B-V8 (+0.22, n=31) y D-V5 (+0.12,
  n=74) son ruido con ese tamaño (p 0.2); no se persiguen.
- Variantes de horizonte largo (V8/V9) dejan 7-41 trades en un año: sin potencia estadística con 12 meses.
- Nada cumple "p<alpha, exp OOS>0, n>=100", por lo tanto **no hay nada que cablear**. Resultado negativo registrado.
- Siguiente paso con sustento: no más variantes sobre estos candidatos; medir selección adversa real del límite (requiere libro/trades,
  no disponibles gratis históricamente) o ampliar muestra (más años, otros pares) antes de nuevos intentos. Cada intento extra sube K.
- Limitaciones: ~1 año de un solo régimen de mercado; costos taker/maker nivel base sin descuentos; slip 0.01 % supuesto; trades sin solape pero
  autocorrelacionados (p normal es aproximado).
