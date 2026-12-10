# Guarda "cuchillo / impulso en contra" en Analizar ahora (2026-12-10)

## Caso
Captura del usuario: en 5m BTC cae 1.5 h con velas rojas seguidas de ~50,400 a 49,200 y pierde el piso/nivel clave 49,464.
`analizar.py` daba **LONG a mercado** porque el puntaje (0.6·sesgo 1h + 0.4·flujo) seguía positivo: el sesgo 1h tarda en girar,
y nada miraba el movimiento de los últimos 30-90 min ni si el soporte ya se había roto. Ninguna señal direccional tiene ventaja
comprobada (`confirmacion.md`), así que el arreglo es de **coherencia y riesgo**, no de predicción.

## Regla implementada (`btcintel/analizar.py`: `impulso`, `guarda`, constantes `IMP_*`)
- z(w) = log(precio / cierre 1m de hace w min) / (sigma60 · sqrt(w/60)), w ∈ {30, 60, 90}. sigma60 = `primer_paso.sigma_horizonte`
  (sin ella, realizada de 1m). z_contra = max_w(−d·z(w)).
- Piso roto (LONG): un nivel (borde inferior de zona micro, nivel clave/soporte/cuantil de `extras`, o el mínimo 5m de las 2 h previas
  a la última hora) que el último cierre 5m perdió, habiendo cerrado en/encima de él en la última hora (12 velas 5m). Espejo para SHORT.
- **Dispara si z_contra ≥ 2 o (soporte/resistencia roto y z_contra ≥ 1.5)**. Bloquea también entradas límite (`IMP_SOLO_MERCADO=False`:
  con solo-mercado quedaban 228 casos "contra > 2σ" vía límite en train).
- Efecto: no hay entrada; el plan pasa a **condicional**. LONG bloqueado → "long solo si recupera X con cierre 5m encima" (X = piso
  perdido más cercano; si no hay, la resistencia micro) y "short si pierde W". Frase: "Cae con fuerza (3.6× lo normal en 90 min),
  rompió el piso $49,464: no compres todavía. Espera: …". Campos nuevos: `guarda` {activa, lado_bloqueado, motivos, frase}, `impulso`.
- Engine pasa `velas=` (1500 velas 1m cerradas, `engine._velas_cerradas`).

## Prueba con datos reales (`python3 -m btcintel.research.guarda_impulso 2025-01 2026-11 15`, luego `informe()`)
- Klines 1m BTCUSDT (data.binance.vision), 67,057 orígenes cada 15 min, 2025-01..2026-11. Train < 2026-06-01 (49,536), test ≥ (17,521).
- Entradas reconstruidas causalmente: sesgo = `bias.score_series` (1h); flujo = `orderflow.compute_tf/agregar` 1m/5m/15m con taker_buy
  de klines (sin footprint/ballenas/OI/liquidaciones); zonas = `micro_levels.compute_tf`; ATR 5m y sigma60 como el motor. Sin nivel clave
  (contexto de niveles no reproducible aquí): en vivo la guarda ve además el nivel clave.
- Resolución: `feedback.resolver_lado` (stop primero si stop y objetivo en la misma vela; expira 4 h). **Corrección de fill**: el
  condicional entra al cierre 1m que cruza el trigger (`_r_fill`), no al trigger; con el fill del resolver (optimista) "siempre
  condicional" parecía +0.115 R/origen mejor, con fill realista +0.02 (train) y +0.001 (test, n.s.). Ver DECISIONS 39 (bug a corregir).
- Métrica principal: R por origen (sin operación = 0), diferencia con/sin guarda e IC95 por bootstrap de bloques de 1 día (2000).
  Peor racha y DD se calculan sobre orígenes solapados (cada 15 min): sirven para comparar, no son rachas de una cuenta real.

| Periodo | Regla | Disparos | Dif R/origen [IC95 bloques] | R en disparos sin→con | exp R/trade | % stop | peor racha | long/short contra > 2σ |
|---|---|---|---|---|---|---|---|---|
| train | z≥2 | 394 (0.8 %) | +0.0001 [−0.0008, +0.0012] | −0.134 → −0.118 | −0.1420 → −0.1418 | 58.0 → 58.0 | 55 → 55 | 394 → 0 |
| train | **z≥2 ∪ (roto ∧ z≥1.5)** | 1,803 (3.6 %) | −0.0000 [−0.0021, +0.0023] | −0.110 → −0.111 | −0.1420 → −0.1416 | 58.0 → 57.9 | 55 → 55 | 394 → 0 |
| train | z≥2 ∪ (roto ∧ z≥1) | 6,807 (13.7 %) | +0.0005 [−0.0040, +0.0051] | −0.130 → −0.126 | −0.1420 → −0.1400 | 58.0 → 57.4 | 55 → 52 | 394 → 0 |
| test | z≥2 | 171 (1.0 %) | −0.0011 [−0.0028, +0.0009] | −0.148 → −0.256 | −0.1237 → −0.1247 | 55.3 → 55.3 | 80 → 80 | 171 → 0 |
| test | **z≥2 ∪ (roto ∧ z≥1.5)** | 727 (4.1 %) | +0.0030 [−0.0016, +0.0079] | −0.196 → −0.124 | −0.1237 → −0.1201 | 55.3 → 54.9 | 80 → 80 | 171 → 0 |

Otras (train, todas n.s.): z≥1.5 +0.0001; z≥2.5 deja 295/394 casos contra 2σ; racha 5m ≥ 8 +0.0004; EMA9<EMA21 5m y 15m ∧ z≥1
+0.0009; roto solo estructural ∧ z≥1.5 −0.0001. "Roto" sin exigir movimiento ocurre en 72 % de los planes direccionales: no discrimina.
Lado a favor del impulso a mercado (en vez de condicional), regla elegida: train +0.0012 [−0.0029, +0.0054], test +0.0056
[−0.0011, +0.0120]: tampoco significativo; se descarta porque sería adivinar dirección (el condicional ya cubre ese lado con cierre 5m).
En los disparos de la regla elegida, % stop sin→con: train 57.6 → 53.1, test 61.6 → 52.2.

## Decisión
Parámetros elegidos solo con train: entre las reglas que eliminan los casos "lado contra movimiento > 2σ" sin empeorar
(IC incluye 0), se toma la que además recoge el criterio de "soporte roto" del caso real con el umbral de movimiento más alto
que no pierde casos (z≥2 ∪ roto ∧ z≥1.5). Test: confirma (no empeora; IC [−0.0016, +0.0079]) y 171 → 0. **No es una ventaja**: la
expectativa sigue negativa (−0.12 a −0.14 R por trade, costos 0.10 %) con o sin guarda; la guarda solo evita planes incoherentes.

## Seguimiento del plan (`seguir`)
Direccional guarda `soporte` (borde lejano de la zona que lo justifica). Abierto + cierre 5m posterior más allá de ese nivel →
`invalidado` (final). Stop tocado → `stop`. Sin activarse (o abierto sin resolver) en 240 min → `caducado`. Nuevo `vigente` (bool) y
`aviso_estado` ("… Pulsa «Analizar ahora» para uno nuevo."). La web (otro agente) debe mostrar `aviso_estado` y tratar
`invalidado`/`caducado` como fin (hoy `app.js` solo reconoce stop/obj1/obj2).
