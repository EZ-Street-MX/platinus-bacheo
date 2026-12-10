# Reemplazo automático del plan de "Analizar ahora" (re-plan) — 2026-12-10

## Pregunta
El usuario no quiere pulsar "Plan nuevo": la app debe cambiar el plan sola "cuando lo vea necesario", con seriedad. Hoy
(`engine.analizar`, `analizar.seguir`) el plan vigente se mantiene hasta stop / obj. 1 / invalidado (cierre 5m más allá del soporte)
/ caducado (30 min) y el usuario debe volver a pulsar. ¿Cuándo debe la app **reemplazar** el plan sin que nadie pulse nada?
Hechos de partida (no se re-discuten): sin ventaja direccional; plan scalp con entrada: obj. 1 13 %, stop 33 %, caduca 54 %,
−0.316 R/op. (`scalping.md`, test 2026-06..11); costos 0.06 %/lado taker.

## Investigación breve: cómo deciden reemplazar un plan/posición quienes lo hacen en serio
1. **Costo de cambio e histéresis (opciones reales; Dixit-Pindyck 1994; banda de no-operar con costos proporcionales:
   Magill-Constantinides 1976, Davis-Norman 1990, Gârleanu-Pedersen 2013).** Con un costo fijo/proporcional por cambiar, la política
   óptima es una banda: no se toca nada mientras el estado esté dentro; se cambia solo al salir, y la banda crece con el costo y la
   incertidumbre. Pro: formaliza "no cambiar por cambiar". Contra: necesita un valor esperado de cada alternativa; con ventaja ≈ 0
   la banda óptima es "infinita" para posiciones abiertas (ver argumento abajo).
2. **Detección secuencial de cambio (control de calidad: CUSUM de Page 1954, Page-Hinkley, Shiryaev-Roberts; SPRT de Wald).**
   Se acumula evidencia de que el régimen cambió y se actúa al cruzar un umbral fijado por la tasa de falsas alarmas (ARL).
   Pro: controla explícitamente cuántas veces "salta" (falsas alarmas/h). Contra: detecta cambio de régimen, no dice qué plan es mejor;
   el umbral se calibra con datos. Ya existe un detector de este tipo en la app: la guarda de impulso (z de 30-90 min contra el lado).
3. **Decisión bayesiana con umbral de mejora del valor esperado (teoría de la decisión; valor de la información).** Cambiar si
   E[valor nuevo] − E[valor actual] − costo de cambio ≥ δ, con permanencia mínima. Pro: coherente y explicable. Contra: depende de la
   calibración del modelo; con un modelo sin ventaja (calibrado ≈ martingala) la mejora esperada de una posición abierta es ≈ −costo.
4. **Reglas de trading "stop-and-reverse"/trailing (Parabolic SAR de Wilder 1978; Kaminski-Lo 2014 "When do stop-loss rules stop
   losses?").** Cambian de lado o ajustan el stop por reglas mecánicas. Kaminski-Lo: las reglas de stop solo añaden valor si los
   retornos tienen persistencia (momentum); bajo paseo aleatorio restan (costos). Pro: simples. Contra: nuestro caso es paseo aleatorio
   neto de costos → cada reversa paga 0.12 % sin compensación esperada; maximizan el "flip-flop".
5. **Dispositivos de compromiso y disparadores predefinidos (aviación: criterios de aproximación estabilizada → "go-around" solo
   si se viola un criterio listado; medicina: protocolos y escalas de alerta temprana tipo NEWS que fijan qué cambia el tratamiento;
   ingeniería de control: termostato/disparador Schmitt con banda muerta y tiempo mínimo de permanencia).** Pro: predecibles, generan
   confianza, evitan el sesgo de acción. Contra: rígidos; si los disparadores no tienen valor, solo añaden cambios.
6. **Modelos de cambio de régimen (Hamilton 1989; filtros de Kalman/HMM).** Reestiman el estado oculto y re-optimizan. Contra: aquí
   el único "régimen" medible y útil es la volatilidad (σ15 HAR ya existe); la dirección no es predecible.

**Argumento central (antes de mirar datos).** Si la ventaja direccional es ≈ 0, el P&L bruto esperado de mantener una posición
abierta desde ahora es ≈ 0 y el de abrir otra también; reemplazar una posición abierta cuesta un ida y vuelta extra (0.12 %), así
que su valor esperado es ≈ −0.12 % por reemplazo. Solo puede justificarse por riesgo (DD) o coherencia, no por expectativa. Reemplazar
un plan **pendiente** (sin entrar) no cuesta comisiones: ahí el cambio es casi gratis y es donde una política podría ayudar
(p. ej. retirar una orden cuyo contexto ya no existe). Por eso la hipótesis nula a batir es P0.

## Pre-registro (escrito ANTES de correr nada con datos; 2026-12-10)
**Datos y periodos.** Klines 1m BTCUSDT (data.binance.vision). **Dev = 2025-01-01..2026-05-31** (17 meses). **Holdout final =
2026-06-01..2026-11-30, sellado**: no se corre hasta que el crítico revise este diseño y los resultados de dev; se corre una sola vez
con lo elegido. Advertencias conocidas: los parámetros scalp (k=2 σ15, colchón 0.5, riesgo mín. 0.3) se eligieron con datos
< 2026-06 (= dev) y el holdout ya se usó como "test" del modo scalp (no de ninguna política de re-plan); el HAR de σ15 está ajustado
hasta 2025-11. Ambas cosas afectan a todas las políticas por igual a través de los planes; **pero P2 (y P_seg, fase 2) usan además
`primer_paso.prob_tp_antes_stop`, cuya tabla está entrenada hasta 2025-12-01 (dentro de dev) y con holdout propio 2025-12..2026-12,
usado para elegir su fuente g/a1**: para ellas dev es en parte dentro de muestra y el holdout no es virgen (corrección del crítico).

**Planes.** En cada cierre 5m τ (rejilla de decisión) se reconstruye causalmente el plan scalp con el código real
`analizar.analizar(modo_plan="scalp")` y las mismas entradas de `scalping_bt` (sesgo 1h real, flujo de taker_buy, zonas micro 1m/5m,
ATR 5m, σ15/σ60 de `primer_paso`, velas para la guarda; sin nivel clave ni footprint). "Accionable" = no `no_entres` y escenario
principal con `vale != "no"` (como `scalping_bt._plan(obedece=True)`); si no, la app muestra NO ENTRES (sin plan).

**Simulación secuencial (una cuenta, sin solapes).** Estado = plan vigente o ninguno. Resolución en velas 1m con
`scalping_bt._lado` (primer toque; salida completa en obj. 1; stop gana en empate; límite: en la vela del fill solo cuenta el stop;
condicional entra al cierre 1m que cruza; vida 30 min; caduca → cierre a mercado). Añadido para igualar `seguir`: **invalidado** =
cierre 5m posterior a la activación más allá de `soporte` → salida a ese cierre. Costos 12 bps ida y vuelta por operación.
Un reemplazo de un plan **abierto** sale a mercado al cierre 1m de τ (paga su ida y vuelta) y el plan nuevo empieza de cero (si entra,
paga otro ida y vuelta) — supuesto conservador: no se "arrastra" la posición aunque el nuevo plan sea del mismo lado.
Reemplazar un plan **pendiente** lo cancela sin costo.

**Políticas candidatas** (evaluadas en cada τ con plan vigente no terminal):
- **P0 (referencia, comportamiento actual automatizado):** nunca reemplaza a mitad de vida. Al terminar (obj1/stop/invalidado/
  caducado) o si no hay plan, adopta el plan de τ (si es accionable).
- **P1 = P0 + disparadores duros** (aviación/protocolo): reemplaza si (a) **salto de volatilidad**: σ15(τ)/σ15(creación) ≥ 1.5 o ≤ 1/1.5
  (la geometría stop/objetivo quedó mal medida), o (b) **plan pendiente obsoleto**: entrada límite aún sin llenar y el precio ya tocó el
  obj. 1 desde la creación. (La invalidación estructural del plan abierto ya está en P0.)
- **P2 = umbral de mejora del valor esperado + permanencia mínima** (decisión bayesiana con banda de no-cambio): solo si el plan vigente
  lleva ≥ 10 min. VE bruto (% del nocional) de un lado en el precio x = p_tp·|tp1−x|/x − p_stop·|x−stop|/x, con p_tp = `primer_paso.
  prob_tp_antes_stop(x, tp1, stop, lado, σ15(τ), 15, hora)` y p_stop la misma función con tp/stop y lado intercambiados (masa sin
  resolver ≈ 0). x = precio actual si está abierto o el nuevo es a mercado; la entrada si es límite pendiente. Δ = (VE_nuevo − 0.12) −
  (VE_vigente − [0 si abierto, 0.12 si pendiente]); "nuevo" puede ser NO ENTRES (VE_nuevo − 0.12 := 0). **Reemplaza si Δ ≥ 0.05 %**.
  Sin probabilidad calibrada (fuera de rejilla) o vigente/nuevo condicional pendiente → no reemplaza.
- **P3 = detección secuencial (CUSUM/Page) con la guarda de impulso existente:** reemplaza un plan con lado definido (direccional o
  condicional ya activado) si en τ `analizar.guarda(impulso(τ), lado)` dispara contra ese lado (z_contra ≥ 2 o soporte roto ∧ z ≥ 1.5).
- **Controles al azar emparejados** (diagnóstico, no candidatos): para cada Pk, reemplazo aleatorio en pasos con plan vigente con
  probabilidad q = reemplazos_Pk / pasos_vigentes_Pk, 20 semillas. Si Pk no supera al azar con su misma tasa, el disparador no aporta.

**Métricas** (dev, por política): operaciones; exp. R/op.; exp. %/op.; **R neta por hora** (primaria) y % del nocional por hora;
cambios de instrucción por hora (= adopciones de un plan accionable + reemplazos de un accionable por NO ENTRES; lo que el usuario ve
cambiar); reemplazos a mitad de vida por hora; % de reemplazos mejores que mantener (contrafactual en el mismo camino: mantener = el
plan vigente resuelto con reglas P0; reemplazar = salida en τ (0 si pendiente) + plan nuevo resuelto con reglas P0; en % del nocional);
dif. media del contrafactual; DD máx. en R acumulada (cuenta única, real) y peor racha de pérdidas.

**Criterio de aceptación (gate).** Pk (k = 1..3) reemplaza a P0 solo si (i) el IC de [R/h(Pk) − R/h(P0)] por bootstrap de bloques de
1 día (3000 remuestreos, mismos días para ambos) al nivel Bonferroni **α = 0.05/3 (percentiles 0.83-99.17)** queda **entero > 0**, y
(ii) **cambios/h(Pk) ≤ min(2.0, 1.25 × cambios/h(P0))**. Justificación del tope: con vida de 30 min, más de 2 cambios/h significa
reemplazar planes más rápido que su propia vida (el usuario no alcanza a ejecutar uno); 1.25× limita a +25 % las interrupciones sobre
lo que ya produce P0 (en niveles se aceptó ~1-2 cambios/h, `niveles_v2.md`). Si varias pasan, gana la de mayor R/h; si ninguna, **P0**.
Secundario (no decide): %/h, DD, contrafactual y control al azar. Con el elegido se corre el holdout una vez y debe repetir (i) al 95 %
y (ii); si no, P0.

**Parámetros fijos, no se ajustan en dev:** 1.5× σ, 10 min, 0.05 %, guarda tal cual. Máx. 3 reintentos por fallo de código.

## Resultados dev (corrida 2026-12-10; `python3 -m btcintel.research.replan_bt planes dev` ~12 min, luego `informe dev`)
148,489 cierres 5m con plan (2025-01..2026-05, 12,374 h; datos solo hasta 2026-05: las últimas ~10 h de dev se pierden por exigir
600 velas futuras). Salida completa en `.cache/replan_dev.json`. IC = bootstrap bloques 1 día, Bonferroni 98.33 %.

| Pol. | Ops | exp R/op | exp %/op | R/h | %/h | cambios/h (tope 0.539) | reemplazos (/h) | reemplazo mejor que mantener | dif. contraf. %/reempl. | DD máx R | racha | dif R/h vs P0 [IC 98.33 %] | azar ≥ Pk |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| P0 | 3,342 | −0.333 | −0.130 | −0.0899 | −0.0351 | 0.431 | 0 | — | — | 1,112 | 22 | — | — |
| P1 | 3,390 | −0.328 | −0.127 | −0.0898 | −0.0348 | 0.453 | 249 (0.020) | 23.3 % | −0.0006 | 1,111 | 21 | +0.0001 [−0.0018, +0.0020] | 30 % |
| P2 | 3,382 | −0.320 | −0.123 | −0.0874 | −0.0337 | 0.534 | 1,058 (0.086) | 52.2 % | +0.029 | 1,080 | 21 | +0.0026 [−0.0013, +0.0064] | 0 % |
| P3 | 3,375 | −0.330 | −0.128 | −0.0901 | −0.0350 | 0.442 | 130 (0.011) | 56.9 % | −0.0009 | 1,114 | 22 | −0.0002 [−0.0020, +0.0017] | 60 % |

P0 por resultado: obj1 457, stop 1,071, caduca 1,263, invalidado 551. P2: stop 816 (−24 %), 732 salidas por reemplazo.
Qué reemplaza cada una: P1 = 124 pendiente→NO ENTRES, 55 pendiente→plan, 53 abierto→NO ENTRES, 17 abierto→plan;
P2 = 732 abierto→NO ENTRES, 324 pendiente→NO ENTRES, 2 pendiente→plan (en la práctica es una **regla de salida anticipada**, no un
re-plan); P3 = 67 abierto→NO ENTRES, 61 abierto→plan.

**Gate: ninguna pasa → P0.** P2 es la única con señal coherente (mejor punto en R/h y %/h, menos stops, DD algo menor, 0/20 controles
al azar con su misma tasa la igualan, contrafactual +0.029 %/reemplazo), pero su IC Bonferroni incluye 0 y roza el tope de cambios
(0.534 vs 0.539). Holdout 2026-06..11 **no abierto**. Todas siguen con expectativa negativa (~−0.33 R/op): ninguna crea ventaja.
DD máx en R es de la cuenta secuencial real del periodo (1 R de riesgo por operación, sin interés compuesto).

## Supuestos explícitos (para el crítico)
1. Reemplazar un plan abierto = salir y re-entrar (dos ida y vuelta) aunque el nuevo sea del mismo lado: penaliza P1/P3.
2. Decisiones solo en cierres 5m; el condicional entra al cierre 1m que cruza (`_lado`), no al cierre 5m como `seguir` en vivo.
3. Salida completa en obj. 1 (no se sigue a obj. 2), igual que `HISTORIAL_SCALP`.
4. VE de P2 con `primer_paso` a 15 min (masa sin resolver = 0; vida del plan 30 min): aproximación, no modelo de la vida completa.
5. Planes reconstruidos sin nivel clave/footprint/ballenas; σ15 HAR ajustado hasta 2025-11 (dentro de dev).
6. Contrafactual en % del nocional (los R de planes distintos no son comparables); día del bootstrap = día de adopción del plan.

## Pre-registro fase 2 (2026-12-10; revisión del crítico "aceptar con cambios"; escrito ANTES de re-correr)
**Cambios de método** (se re-corre dev para todas):
1. **Condicional entra al cierre 5m** que cruza el trigger (como `analizar.seguir`, analizar.py:709-711), al precio de ese cierre;
   antes era el cierre 1m. Implementado como `scalping_bt._lado(..., paso_trig_ms=300_000)` (por defecto 60_000 = comportamiento previo).
2. **P_null** = no regenerar nunca: NO ENTRES por defecto, 0 operaciones (R/h = 0). Se juzga **P0 contra P_null** con el mismo gate
   (IC de ΔR/h entero > 0); se reporta ΔR/h de todas contra P_null.
3. **Control emparejado de P2** (`azar_salida`): salida/cancelación al azar a NO ENTRES (nunca adopta plan nuevo), solo en pasos con
   permanencia ≥ 10 min, con probabilidad separada para abierto y pendiente igual a la tasa observada de P2 en cada estado, 20 semillas.
   P2 se documenta como **"salida anticipada"**, no re-plan (1,056 de 1,058 reemplazos eran a NO ENTRES).
4. **P_seg** (regla de seguridad en vivo propuesta por el crítico; parámetros fijos desde ya):
   - En un cierre 5m sin plan vigente se muestra plan solo si es accionable, **direccional** (el condicional no tiene VE computable con
     un solo lado; se muestra NO ENTRES) y su **VE neto > 0**: `ve_pct(x)` − 0.12 % > 0 (x = precio si es a mercado, entrada si es
     límite; `primer_paso` a 15 min con σ15 y hora UTC, como P2). Si no, NO ENTRES.
   - El plan vigente nunca se reemplaza a mitad de vida; sí sale por invalidación con cierre 5m (ya en las reglas P0).
   - Tras stop / caducado (incluye no activado y lado activado con NO ENTRES) / invalidado: **30 min** sin plan nuevo (tras obj. 1, no).
   - **Pausa** hasta las 00:00 UTC siguientes tras 3 pérdidas seguidas (r < 0; un r > 0 reinicia la cuenta) o R acumulada del día UTC
     ≤ −3; las cuentas se reinician cada día UTC. Día de una operación = día de su cierre.
**Gate dev fase 2.** (a) P1..P3 contra P0 como en fase 1 (Bonferroni 0.05/3). (b) P0 y P_seg contra P_null: IC Bonferroni 0.05/2 de
ΔR/h; "mejora a no operar" solo si queda entero > 0. Reportar además ops/h, R/op, % del tiempo con plan mostrado.
**Holdout 2026-06..11 (se abre una sola vez, después de dev fase 2; uso restringido).** No es virgen para P2/P_seg (tabla `primer_paso`
y su selección g lo solapan; HAR hasta 2025-11) ni para los parámetros scalp (ya se miró como test). Solo se corre: **H1** P0 vs P_null
y **H2** P_seg vs P_null, IC 0.05/2 por bootstrap de bloques de 1 día (3000). H1: si el IC queda entero < 0, "regenerar a ciegas
pierde frente a no operar"; si incluye 0, "sin evidencia de diferencia". H2: P_seg solo se declara mejor que no operar si el IC queda
entero > 0; si no, P_seg queda como **limitador de daño** (se informa cuánto pierde frente a P_null y cuánto menos que P0), nunca como
ventaja. P1..P3 no se corren en el holdout.

## Resultados fase 2 (2026-12-10; condicional al cierre 5m; `.cache/replan_dev.json`, `.cache/replan_holdout.json`)
**Dev** (148,489 cierres 5m, 12,374 h; 7.8 % de los cierres con plan accionable). ΔR/h vs P_null: IC 97.5 % para P0/P_seg
(Bonferroni 0.05/2), 95 % descriptivo para P1..P3; vs P0: IC 98.33 %.

| Pol. | Ops/h | R/op | R/h | % tiempo con plan | cambios/h (tope 0.514) | reempl. (abierto/pend.) | mejor que mantener | ΔR/h vs P_null | ΔR/h vs P0 | azar ≥ Pk |
|---|---|---|---|---|---|---|---|---|---|---|
| P_null | 0 | — | 0 | 0 | 0 | — | — | — | — | — |
| P0 | 0.251 | −0.327 | −0.0821 | 13.5 | 0.411 | 0 | — | −0.082 [−0.091, −0.073] | — | — |
| P1 | 0.255 | −0.319 | −0.0813 | 13.3 | 0.434 | 262 (76/186) | 24.4 % | −0.081 [−0.090, −0.073] | +0.0008 [−0.0010, +0.0026] | 20 % |
| P2 salida anticipada | 0.253 | −0.312 | −0.0789 | 12.5 | 0.504 | 963 (637/326) | 51.2 % | −0.079 [−0.087, −0.071] | +0.0031 [−0.0004, +0.0066] | 0 % (salida al azar emparejada) |
| P3 | 0.253 | −0.324 | −0.0820 | 13.4 | 0.420 | 97 (95/2) | 54.6 % | −0.082 [−0.090, −0.074] | +0.0000 [−0.0015, +0.0015] | 25 % |
| P_seg | 0 | — | 0 | 0 | 0 | 0 | — | 0 | — | — |

- Ninguna pasa contra P0. **P0 pierde frente a no operar** (IC entero < 0). P2 sigue siendo la única con señal coherente (−24 % stops,
  DD 976 vs 1,015 R, 20/20 salidas al azar con la misma tasa y mezcla abierto/pendiente quedan por debajo: −0.0817 R/h de media) pero
  su IC incluye 0: **"salida anticipada" candidata a un pre-registro propio, no adoptada**.
- **P_seg no muestra nunca un plan**: de 11,614 planes accionables, 3,325 son direccionales (el resto condicionales, no evaluables) y su
  VE bruto calibrado es siempre negativo (mediana −0.042 %, máx. −0.029 %); neto tras 0.12 % entre −0.23 y −0.15 %. Es decir, la
  propia tabla calibrada de `primer_paso` dice que ningún plan scalp cubre las comisiones taker. P_seg ≡ P_null por construcción.

**Holdout 2026-06..11 (abierto una vez, 2026-12-10; 52,585 cierres 5m, 4,382 h; uso restringido a H1/H2).**

| Pol. | Ops | Ops/h | R/op | %/op | R/h | % tiempo con plan | DD máx R | racha | ΔR/h vs P_null [IC 97.5 %] |
|---|---|---|---|---|---|---|---|---|---|
| P0 | 1,094 | 0.250 | −0.290 | −0.108 | −0.0725 | 13.1 | 319 | 23 | −0.072 [−0.088, −0.055] |
| P_seg | 0 | 0 | — | — | 0 | 0 | 0 | 0 | 0 |

- **H1: regenerar planes a ciegas pierde frente a no operar** (IC entero < 0; ~−1.7 R por día de 24 h con 1 R de riesgo por operación).
- **H2: P_seg no es mejor que no operar** (es idéntica: 0 operaciones). Solo vale como limitador de daño: evita las −0.072 R/h de P0.

## Regla en vivo que se defiende con esta evidencia (IMPLEMENTADA 2026-12-10: `btcintel/autoplan.py`, `Engine._auto_tick`, snapshot `auto`)
1. **Sin regeneración automática de planes con entrada.** Cuando `seguir` deja el plan no vigente (stop/obj1/invalidado/caducado),
   la app pasa sola a **"Plan terminado · NO ENTRES"** (sin pulsar nada) y no crea otro plan accionable.
2. **Puerta automática = P_seg**: en cada cierre 5m el motor calcula el plan scalp y solo lo muestra como accionable si es direccional
   y `ve_pct − 0.12 % > 0` (`primer_paso` 15 min, σ15, hora UTC), fuera de la espera de 30 min tras stop/caducado/invalidado y fuera de
   la pausa diaria (3 pérdidas seguidas o −3 R en el día UTC). Hoy no se cumple nunca (dev y holdout): el estado normal es NO ENTRES,
   con la frase "Ningún plan cubre las comisiones (VE calibrado < 0)". Se activaría sola si bajaran los costos (maker) o apareciera
   una ventaja validada que cambie la tabla, sin tocar código.
3. **Nunca reemplazar a mitad de vida** (P1/P3 sin evidencia); el plan vigente sí sale por invalidación con cierre 5m (ya en `seguir`).
4. "Plan nuevo" a petición se conserva como información (con `HISTORIAL_SCALP` y el VE neto mostrado), no como recomendación.
