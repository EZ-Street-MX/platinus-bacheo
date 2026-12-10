# Rango v2: ¿se puede mejorar el pronóstico de rango/volatilidad de `rangecast`? (pre-registro + resultados)

Modelo vigente (C0, `btcintel/rangecast.py`, docs/research/rango.md): HAR-RV con log-RV media de 15m/1h/1d (bloques de 5m)
→ sigma_h; cuantiles empíricos normalizados (cierre 10/25/50/75/90; máx/mín 10/50/90) de la ventana de calibración (25 % final).
Código de investigación: `btcintel/research/range_v2.py` (`python3 -m btcintel.research.range_v2`). Solo numpy.

## Pre-registro (escrito el 2026-12-09 ANTES de correr ninguna candidata; no se cambia tras ver resultados)
**Datos**: klines 1m Binance USD-M BTCUSDT y ETHUSDT 2020-12-01..2026-11-30 (cache `data/hist/levels_bt_*.npz`, 3 155 040 velas
por símbolo, sin huecos); posicionamiento `data/hist/posicionamiento/*_{metrics,funding}.npz` (OI, ratios, taker, funding).
**Partición**: DESARROLLO = orígenes con t < 2025-12-01 UTC; PRUEBA FINAL (intocable) = 2025-12-01..2026-11-30 (12 meses).
La prueba final se evalúa UNA vez, solo con las candidatas que pasen desarrollo, al final.
**Protocolo**: el mismo de range_bt (orígenes cada 1 h, horizontes 5m/15m/30m/1h/4h/24h), walk-forward expansivo, primer test a
los 18 meses, reajuste cada 90 días; dentro del entrenamiento 75 % ajuste / 25 % calibración (con hueco ≥ h).
**Embargo**: entre el último origen de entrenamiento y el primero de test, ceil(h/1h)+1 orígenes + 24 h adicionales.
Todas las candidatas se comparan con C0 sobre exactamente los mismos orígenes.
**Métricas** (por símbolo y horizonte): (1) pinball medio de los 5 cuantiles de cierre (≈ CRPS discretizado en 5 cuantiles);
(2) pinball de máx/mín (U/D, q 10/50/90); (3) cobertura del intervalo 10–90 del cierre y de máx/mín; (4) anchura media del
intervalo 10–90 del cierre (% del precio).
**Estadístico primario**: Δ = 1 − media_h( Σ pinball_cierre_cand / Σ pinball_cierre_C0 ) sobre los 6 horizontes.
**Significancia**: bootstrap por bloques móviles de días (bloque 10 días, 2000 réplicas), p una cola centrado
(p = P*(Δ* − Δ ≥ Δ)). Bonferroni sobre 9 candidatas (8 + 1 combinación): α = 0.05/9 = 0.0056.
**Pasa DESARROLLO** si: BTC Δ>0 con p<α; ETH Δ>0 (réplica); cobertura 10–90 del cierre en [0.78, 0.82] en los 6 horizontes y ambos
símbolos; pinball de máx/mín no empeora > 0.5 % (media de horizontes).
**Se IMPLEMENTA** solo si en la PRUEBA FINAL (12 meses) la candidata elegida cumple: BTC Δ>0 con p < 0.05/(nº candidatas llevadas
a la prueba final), ETH Δ>0, cobertura 10–90 del cierre en [0.78, 0.82] en todos los horizontes de ambos símbolos y máx/mín
no empeora > 0.5 %. Si nada gana: C0 se queda y se registra el negativo.

**Candidatas** (todas causales; el objetivo del HAR sigue siendo la RV media futura; NaN en rasgos extra → media de entrenamiento):
- C1 HAR multi-escala: log-RV de 5m, 15m, 1h, 4h, 1d, 1 semana (en vez de 15m/1h/1d).
- C2 Estacionalidad intradía/semana: C0 + log del factor estacional (perfil hora-de-semana de la RV, estimado SOLO en
  entrenamiento) medio en los h bloques futuros y en la última hora.
- C3 Rango de Parkinson: C0 + HAR sobre la varianza de Parkinson realizada (suma de ln(h/l)²/(4 ln2) de velas 1m) en 15m/1h/1d.
- C4 Régimen de volatilidad: sigma de C0, pero tablas de cuantiles normalizados por tercil de log(F/RV media 30 d) (cortes de calibración).
- C5 Posicionamiento: C0 + log|funding| último liquidado, |Δlog OI| 1h y 24h, |log ratio taker|, log ratio cuentas L/S (dato ≤ inicio del bloque).
- C6 Apalancamiento (Corsi-Reno): C0 + partes negativa y positiva del retorno 1h y 24h normalizado por la vol 24h.
- C7 Cuantiles asimétricos por tendencia: sigma de C0, tablas por tercil del retorno 24h normalizado (z = r_24h / vol 24h).
- C8 Mezcla con ETH (o BTC para ETH): C0 + log-RV 1h y 1d del otro símbolo (mismo bloque de tiempo).
- C9 Combinación: rasgos de todas las candidatas de rasgos que pasen desarrollo + la tabla condicional (C4 o C7) que pase con mayor Δ.
  Solo se evalúa si ≥ 2 candidatas pasan desarrollo.

## Resultados
### Desarrollo (orígenes 2022-06..2025-11, ~30.5k por horizonte y símbolo; `data/range_v2_dev.json`; C9 en `data/range_v2_dev_c9.json`)
Δ = mejora relativa del pinball de cierre vs C0 (media de 6 horizontes); ext = cambio del pinball máx/mín (negativo = mejor);
cob80 = rango de coberturas 10–90 del cierre en los 6 horizontes; ancho = media del intervalo 10–90 del cierre (% del precio).
| cand | BTC Δ | p | ext | cob80 | ancho | ETH Δ | p | ext | cob80 | ancho | dev |
|---|---|---|---|---|---|---|---|---|---|---|---|
| C0 | — | — | — | 0.787–0.806 | 1.706 | — | — | — | 0.794–0.799 | 2.311 | ref |
| C1 multi-escala | +0.11 % | <0.0005 | −0.27 % | 0.784–0.804 | 1.677 | +0.11 % | <0.0005 | −0.30 % | 0.794–0.801 | 2.287 | pasa |
| C2 estacional | +0.27 % | <0.0005 | −0.66 % | 0.787–0.807 | 1.693 | +0.14 % | <0.0005 | −0.36 % | 0.795–0.799 | 2.301 | pasa |
| C3 Parkinson | +0.09 % | <0.0005 | −0.31 % | 0.785–0.806 | 1.705 | +0.06 % | <0.0005 | −0.22 % | 0.796–0.800 | 2.313 | pasa |
| C4 régimen vol | −0.05 % | 0.975 | −0.03 % | 0.784–0.802 | 1.682 | −0.03 % | 0.82 | −0.06 % | 0.794–0.799 | 2.289 | no |
| C5 posicionamiento | +0.03 % | <0.0005 | −0.06 % | 0.787–0.805 | 1.698 | +0.01 % | 0.064 | 0.00 % | 0.796–0.800 | 2.311 | pasa (justo) |
| C6 apalancamiento | 0.00 % | 0.36 | −0.04 % | 0.787–0.806 | 1.706 | −0.02 % | 0.90 | −0.04 % | 0.794–0.799 | 2.314 | no |
| C7 asimetría tendencia | 0.00 % | 0.51 | −0.01 % | 0.786–0.806 | 1.727 | +0.01 % | 0.38 | −0.04 % | 0.795–0.798 | 2.328 | no |
| C8 mezcla ETH/BTC | −0.02 % | 0.90 | +0.07 % | 0.791–0.812 | 1.727 | 0.00 % | 0.22 | −0.03 % | 0.794–0.801 | 2.328 | no |
| C9 = C1+C2+C3+C5 | +0.47 % | <0.0005 | −1.24 % | 0.782–0.803 | 1.656 | +0.33 % | <0.0005 | −0.82 % | 0.796–0.800 | 2.268 | pasa |
- C9 por horizonte (BTC, mejora pinball cierre): 5m +0.21, 15m +0.27, 30m +0.22, 1h +0.34, 4h +0.73, 24h +1.02 %. Cobertura anual
  BTC 5m en 2025: 0.759 (fuera de ±2 pp ese año, también en C0 la deriva 2024-25 existe; el conformal adaptativo de feedback.py la corrige en vivo).
- Desviación documentada: la 1ª corrida de C5 explotó (Δ −2000 %) porque el OI de Binance tiene valores 0 (glitch) → log ~ −20.
  Corrección de limpieza (no de ajuste): OI/taker/ratio <= 0 = faltante. Se re-corrieron TODAS las candidatas; el resto no cambió.
- C4 y C7 (tablas condicionales) no aportan: la normalización por sigma ya absorbe el régimen; la tendencia de 24 h no hace
  asimétricos los cuantiles de forma útil (coherente con la ausencia de ventaja direccional, docs/research/entrenamiento*.md).
- C6 (apalancamiento) y C8 (ETH) no aportan sobre el HAR propio.

### Regla para la prueba final (fijada ANTES de abrirla)
Se llevan C1, C2, C3, C5 y C9 (5 candidatas) → α final = 0.05/5 = 0.01. Candidata ELEGIDA para implementar = la de mayor Δ BTC
en desarrollo = **C9**; las otras se reportan como información. Si C9 falla en la prueba final, no se implementa nada.

### Prueba final (2025-12-01..2026-11-30, corrida única, ~8.75k orígenes por horizonte y símbolo; `data/range_v2_final.json`)
| cand | BTC Δ | p | ext | cob80 | ancho | ETH Δ | p | ext | cob80 | ancho | final |
|---|---|---|---|---|---|---|---|---|---|---|---|
| C0 | — | — | — | 0.789–0.810 | 1.584 | — | — | — | 0.780–0.821 | 2.187 | ref |
| C1 | +0.07 % | 0.12 | −0.18 % | 0.789–0.809 | 1.564 | +0.13 % | 0.008 | −0.33 % | 0.775–0.819 | 2.138 | no (p, cob) |
| C2 | +0.28 % | <0.0005 | −0.67 % | 0.789–0.810 | 1.571 | +0.20 % | <0.0005 | −0.51 % | 0.782–0.821 | 2.178 | no (cob ETH 24h 0.821) |
| C3 | +0.10 % | <0.0005 | −0.30 % | 0.791–0.810 | 1.587 | +0.09 % | <0.0005 | −0.27 % | 0.780–0.821 | 2.186 | no (cob ETH 24h 0.821) |
| C5 | +0.01 % | 0.28 | −0.02 % | 0.789–0.810 | 1.583 | +0.02 % | 0.072 | −0.04 % | 0.780–0.822 | 2.192 | no |
| **C9 (elegida)** | +0.43 % | <0.0005 | −1.12 % | 0.789–0.811 | 1.557 | +0.42 % | <0.0005 | −1.06 % | **0.777**–0.817 | 2.126 | **no (cob ETH 5m 0.777)** |
- C9 por horizonte, BTC: pinball cierre +0.31/+0.07/+0.22/+0.28/+0.85/+0.88 % (5m..24h); cob80 0.789/0.811/0.806/0.811/0.802/0.809.
  ETH: +0.32/+0.17/+0.24/+0.29/+0.77/+0.75 %; cob80 0.777/0.806/0.812/0.817/0.810/0.817 (C0 ETH 5m: 0.780; ETH 24h: 0.821).

## Veredicto: NEGATIVO según el pre-registro → `rangecast` NO cambia (C0 sigue; `btcintel/validated/rangecast.json` intacto)
- La candidata elegida (C9) mejora de forma significativa y estable (dev y prueba final, ambos símbolos) pero la mejora es
  minúscula: pinball de cierre −0.4 %, máx/mín −1.1 %, intervalo 80 % ~1.7–2.8 % más estrecho. Falla el gate de cobertura por
  0.3 pp en ETH 5m (0.777 < 0.78). C2 y C3 fallan por ETH 24h 0.821, donde C0 TAMBIÉN está en 0.821: en estos 12 meses el gate
  de cobertura absoluto lo fallaría el propio modelo vigente; la cobertura depende de la deriva de régimen, no de la candidata.
- No se relaja el gate a posteriori. Lo que se aprendió (para un posible v3 con NUEVO pre-registro y nueva prueba final, que
  solo existirá cuando haya ≥ 6 meses de datos posteriores a 2026-11): (1) el único ingrediente con efecto claro es la
  estacionalidad hora-de-semana (C2, ~60 % de la mejora de C9); (2) escalas extra (5m/4h/1 semana) y Parkinson suman algo;
  (3) posicionamiento (OI/funding), apalancamiento, mezcla con ETH, régimen y asimetría por tendencia NO aportan.
  (4) La cobertura por año oscila ±2–4 pp en todos los modelos: la corrección en vivo es el conformal adaptativo de
  `feedback.py` (docs/research/aprendizaje.md), no la elección de rasgos. Un v3 debería medir cobertura DESPUÉS de ese factor.
- Limitaciones: CRPS aproximado por 5 cuantiles; Brier de toque no recalculado (C0 no cambia); orígenes cada 1 h solapados en
  4h/24h (cubierto por bootstrap de bloques de 10 días); C9 en vivo requeriría OI/funding y el perfil estacional en el JSON.
- Reproducir: `python3 -m btcintel.research.range_v2 --fase dev` (~20 s) y
  `python3 -m btcintel.research.range_v2 --fase final --cands C1 C2 C3 C5 C9=C1+C2+C3+C5 --alpha 0.01`.

## Diagnóstico de cobertura CONDICIONAL (pedido de auditoría; 2026-12-09; solo diagnóstico, no es un nuevo intento de reemplazo)
Prueba final 2025-12..2026-11, cobertura 10–90 del cierre de C0 (vigente) y C2, por tercil de la sigma propia y por hora UTC
(`range_v2.cond_cov`, `data/range_v2_cond_final.json`). Etiqueta de hora h = el pronóstico empieza a las (h+1):00 UTC (orígenes al cierre
del bloque hh:55). n ≈ 364 por hora → error estándar ≈ 0.021: desvíos de ±0.04 en alguna hora suelta pueden ser ruido; los de abajo se repiten
en ambos símbolos y horizontes vecinos (z ≈ −4 a −6).
| | tercil sigma bajo/medio/alto | hora mín | hora máx | tramos fuera de 0.75–0.85 |
|---|---|---|---|---|
| BTC C0 5m | 0.747 / 0.784 / 0.835 | h21 0.688 | h15 0.855 | h0 .742, h4 .748, h15 .855, h21 .688, h23 .725, tercil bajo .747 |
| BTC C0 15m | 0.791 / 0.816 / 0.817 | h21 0.734 | h16 0.855 | h16, h21 |
| BTC C0 1h | 0.813 / 0.816 / 0.802 | h13 0.674 | h18 0.882 | h9 .871, h12 .677, h13 .674, h14 .745, h15 .863, h18 .882, h19 .860 |
| ETH C0 5m | 0.731 / 0.779 / 0.828 | h21 0.663 | h15 0.855 | h0 .732, h11 .732, h15 .855, h21 .663, h22 .715, tercil bajo .731 |
| ETH C0 15m | 0.776 / 0.822 / 0.817 | h21 0.712 | h3 0.860 | h3, h9, h21 |
| ETH C0 1h | 0.808 / 0.824 / 0.823 | h12 0.707 | h18 0.882 | h9, h12 .707, h13 .710, h15, h18 .882, h22 |
| BTC C2 5m / 15m / 1h | 0.743/0.782/0.841 · 0.788/0.818/0.820 · 0.803/0.820/0.806 | h21 .688 · h21 .737 · h13 .701 | | casi los mismos tramos |
| ETH C2 5m / 15m / 1h | 0.735/0.780/0.830 · 0.778/0.819/0.820 · 0.804/0.825/0.824 | h21 .663 · h21 .707 · h13 .729 | | casi los mismos tramos |

**Limitaciones (C0, el modelo vigente)**: la cobertura marginal ~0.80 oculta subcobertura sistemática en
(1) la ventana de 5–15 min que empieza a las 22:00 UTC (0.66–0.73, ambos símbolos);
(2) la ventana de 1 h que empieza a las 13:00–14:00 UTC (0.67–0.71; coincide con la apertura de EE. UU. y los datos macro de 12:30/13:30 UTC; causa no verificada);
(3) el tercil de sigma baja a 5m (0.73–0.75; los mercados quietos tienen saltos relativos más grandes);
y sobrecobertura (intervalo demasiado ancho) a 1 h desde las 16:00–19:00 UTC (0.86–0.88). La estacionalidad (C2) mueve el nivel de sigma,
pero NO corrige estos tramos. **Advertencia en la UI recomendada** (spec para `desarrollador`): marcar el abanico como "cobertura menor
(~70 %)" cuando el pronóstico empiece a las 22:00 UTC (5m/15m), a las 13:00–14:59 UTC (1h), o cuando sigma 5m esté en el tercil bajo de su
historial. Una corrección (cuantiles por franja horaria) exige un nuevo pre-registro y una prueba final con datos posteriores a 2026-11.

## Correcciones en `rangecast.py` (auditoría, 2026-12-09)
- El factor conformal de `feedback.py` se aprende con la cobertura 10–90 del CIERRE → ahora escala SOLO el abanico de cierre
  (`predict(..., f_cierre)`); máx/mín y prob. de toque usan la sigma del modelo, validada en el backtest sin factor.
- `forecast` usaba la vela 1m en curso: `blocks()` acepta un bloque de 5m con 5 velas aunque la 5.ª no haya cerrado (1 de cada 5 minutos).
  Ahora, como `semaforo.calcular`, se usan solo velas cerradas (`now_ms` opcional; sin él se descarta la última). Tests en `tests/test_rangecast.py`.
