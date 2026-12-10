# Línea de tendencia en tiempo real (`btcintel/trendlines.py`) — PRE-REGISTRO (2026-12-10, escrito ANTES de ver resultados de (a)-(c))

Contexto: la tendencia como señal direccional ya se probó sin alfa (tendencia.md, niveles.md, direccion_eventos.md). Aquí NO se
prueba dirección: se miden **propiedades** de una línea de tendencia dibujada automáticamente, para decidir si en la UI lleva cifra
o solo la nota "guía visual, sin ventaja comprobada". Código: `btcintel/research/trendlines_bt.py` (`estab | dev | final`).

## Línea (fija antes de medir; ver docstring de trendlines.py)
Velas 5m cerradas; pivotes ±3 velas; pares de pivotes del mismo tipo (últimos 12, separación >= 6 velas, ventana 24 h), recta en
log-precio; toque <= 0.15·sigma15, violación = cierre del lado contrario > 0.15·sigma15; puntaje por toques ponderados por recencia
(tau 8 h) menos violaciones; >= 3 toques, <= 2 violaciones. Histéresis: reemplazo solo si cierre 5m > 0.5·sigma15 del lado roto,
rival con >= toques+2 y puntaje >= 1.25x, o 12 h sin toque / > 6 sigma15 del precio. sigma15 = HAR de `primer_paso` (mismo que
`primer_paso.sigma_horizonte`, vectorizado como en eventos_bt.sigma15_min). Único ajuste permitido antes de dev: parámetros de
estabilidad mirando SOLO cambios/hora (`estab`, no mira resultados).

## Datos y particiones
Klines 1m Binance USD-M BTCUSDT 2020-12..2026-11 (`.cache/corto_BTCUSDT.npz`). Desarrollo 2021-01-01..2026-05-31 por periodos
(2021, 2022, 2023, 2024, 2025, 2026H1) = walk-forward descriptivo (la línea no tiene parámetros ajustados a resultados, así que no
hay re-entrenamiento: se exige consistencia por periodo). **Holdout 2026-06-01..2026-11-30**: se abre una sola vez, solo para las
propiedades que pasen dev. ETH no se corre (BTC/ETH muy correlacionados; limitación declarada).

## Propiedades (horizonte H = 60 min en velas 1m, k = 1·sigma15, recta FIJA conocida en T, sin look-ahead)
- (a) **Toque**: cada cierre 5m múltiplo de 1 h con línea activa no rota y precio a D in [0.25, 2] sigma15 del lado correcto.
  Éxito = el extremo 1m llega a <= 0.1·sigma15 de la recta antes de que el precio se aleje 1·sigma15 más (empate = no). Sin resolver: excluido.
- (b) **Reacción tras toque**: desde el toque de (a) (dedup por línea y minuto), éxito = se aleja 1·sigma15 de la recta (rebote)
  antes de cruzarla 1·sigma15 (empate = cruce). Secundario descriptivo: retorno firmado a 15 min en sigma.
- (c) **Ruptura**: primer cierre 5m con la línea rota (> 0.5·sigma15). Éxito = avanza 1·sigma15 más en la dirección de ruptura antes
  de volver a tocar la recta.
- (d) **Duración**: horas que cada línea está activa (descriptivo, sin prueba).

## Control (pareado, por evento)
Misma geometría en unidades de sigma (distancia D al precio, lado, pendiente en sigma/vela) aplicada en otro momento T' = T ± 1..7
días (hora entera, aleatorio, semilla 5), con su sigma: mide si la ubicación por pivotes aporta algo sobre la pura geometría.
En (c), T' además exige retorno 5m del mismo signo y |r|/sigma dentro de ×[0.8, 1.25] (controla el impulso que provoca la ruptura).

## Estadística y criterio (todo debe cumplirse)
Diferencia de tasas real − control entre eventos resueltos en ambos; IC95 y p bilateral por bootstrap de bloques de día (2000).
Confirmatorias m = 3 (a, b, c), **Bonferroni alfa = 0.0167**. Pasa dev si p < 0.0167, |dif| >= 3 pp, IC95 excluye 0 y mismo signo en
>= 4 de 6 periodos. Pasa final si en holdout mismo signo e IC95 excluye 0. Solo lo que pasa ambos se muestra con su cifra (holdout,
n, IC). Si nada pasa: la línea se muestra como "guía visual, sin ventaja comprobada".

## Resultados (2026-12-10, BTCUSDT)
**Estabilidad** (`estab`, toda la historia, sin ajustar parámetros): 0.46 cambios/h (2021-2026H1: 0.45-0.48; holdout 0.48);
horas con >= 2 cambios: 7.7 %; cobertura 100 % de las velas 5m. Objetivo <= 1/h cumplido.

**Dev 2021-01..2026-05** (`dev`, pareado real − control, IC95 bootstrap de días, p bilateral):

| Prop. | n | real | control | dif | IC95 | p | por periodo (21/22/23/24/25/26H1) | pasa |
|---|---|---|---|---|---|---|---|---|
| (a) toca antes de alejarse 1σ | 11 828 | 53.6 % | 53.8 % | −0.2 pp | −1.4..+1.0 | 0.77 | +2.2/−0.3/+0.8/+0.2/−4.3/+0.9 | no |
| (b) rebote 1σ antes de cruzar 1σ | 4 762 | 50.2 % | 51.3 % | −1.1 pp | −3.2..+0.9 | 0.29 | +0.7/−1.3/−1.9/−2.9/+1.0/−3.5 | no |
| (c) continúa 1σ tras ruptura | 871 | 46.0 % | 47.3 % | −1.3 pp | −6.0..+3.4 | 0.58 | −8.0/+5.6/+5.9/−3.2/−2.6/−7.0 | no |

(b) secundario: retorno firmado a 15 min tras toque 0.083σ vs 0.093σ control (dif −0.01σ, IC95 −0.06..+0.04).
(d) duración (descriptivo): mediana 1.5 h, p25 0.58 h, p75 2.92 h, n = 21 939 líneas.

**Conclusión: NEGATIVO.** Ninguna propiedad supera al control de misma geometría; la línea se comporta como una recta cualquiera a
la misma distancia y pendiente. **Holdout NO abierto** (sigue intacto). En la UI la línea es "guía visual, sin ventaja comprobada";
solo la duración se muestra, marcada como descriptiva (`btcintel/validated/trendlines.json`, `validadas: {}`).
Reutilizable: para probar otra definición de línea, nuevo pre-registro y `rm .cache/trendlines_BTCUSDT.npz` (caché del tracker, ~3 min).
