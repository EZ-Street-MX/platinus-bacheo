# Niveles v2: estabilidad del piso/techo y propiedades medibles distintas del rebote

Contexto: `niveles.md` ya midió que los niveles de `key_levels` NO rebotan más que niveles al azar (−3 pp). Ese test no se
repite. Aquí: (1) estabilidad de lo que se muestra; (2) otras propiedades por tipo de nivel, pre-registradas.

## 1. Estabilidad (cierre 5m + histéresis)

Implementación: `levels.NivelClaveTracker` (motor: `engine._nivel_clave_tick`) y `micro_levels.MicroTracker`/`hold_zones`.
- Recalcula solo al cierre de vela 5m. Entre cierres solo cambian distancia/cerca/dentro_zona (no rol ni "roto").
- Se mantiene el nivel mostrado hasta: (a) ruptura con cierre 5m (nivel clave: > 0.05 % al otro lado; zonas micro:
  > 25 % del ancho más allá del borde), (b) rival con puntuación ≥ 1.3× (zonas: y ≥ +0.1; una zona re-detectada con centro
  dentro de la mostrada es la misma), (c) ≥ 60 min sin tocarlo y el recálculo propone otro.
- Nivel clave: hueco propio, elegido entre 0.15 % y 1 % del cierre 5m por mayor puntuación SIN tope (la fuerza satura en 1.0);
  ya no "el más fuerte de los 2 más cercanos" (eso lo pegaba al precio y se rompía cada pocos minutos).
- Zonas micro: nunca se inserta una zona nueva entre el precio y la zona mantenida más cercana de ese lado.
- Web: `nkInfo` usa el rol/"roto" del servidor (antes se recalculaba con el precio en vivo y parpadeaba "Piso"/"Techo roto").

Medición: `python3 -m btcintel.research.levels_estabilidad --days 14 --end <fecha>` (BTCUSDT 1m reales, 4 ticks/min
emulados; "antes" es cota INFERIOR del parpadeo real por segundo; sin liquidaciones/absorción históricas).
Resultados (2026-12-10; cambios por hora, media / mediana / % de horas con ≤ 2):

| Qué se muestra | 2026-11-17…12-01 antes | después | 2025-04-01…15 antes | después |
|---|---|---|---|---|
| Nivel clave: precio | 3.41 / 4 | **1.05 / 1 / 95 %** | 3.62 / 4 | **1.02 / 1 / 94 %** |
| Nivel clave: etiqueta (Piso/Techo/roto) | 25.4 / 26 | **0.76 / 1 / 96 %** | 25.3 / 25 | **0.76 / 1 / 96 %** |
| Nivel clave: precio o etiqueta | 27.2 / 28 | **1.08 / 1 / 94 %** | 27.0 / 27 | **1.07 / 1 / 93 %** |
| Zona micro 5m piso+techo, web actual (por px) | 58.5 / 58 | 21.6 / 20 / 3 % | 58.4 / 59 | 21.1 / 20 / 2 % |
| Zona micro 5m, por rol del servidor: piso | – | **1.65 / 1 / 79 %** | – | 1.51 / 1 / 83 % |
| Zona micro 5m, por rol del servidor: techo | – | **1.49 / 1 / 82 %** | – | 1.54 / 1 / 80 % |
| Zona micro 1m piso+techo, web actual (por px) | 78.9 / 79 | 21.5 / 20 | 79.2 / 78 | 21.1 / 20 |

Lectura: el nivel clave (línea gruesa y hero) cumple ≤ 2 cambios/h en ~94 % de las horas (antes 0-7 %). Las zonas micro cumplen
por línea (piso ~1.6/h, techo ~1.5/h) SOLO si la web elige por el rol del servidor; `microShown` (web/app.js) sigue eligiendo
la zona más cercana por centro vs precio en vivo y por eso aún parpadea ~21/h (de 58-79). **Pendiente para desarrollador**:
en `microShown`, piso = zona con `tipo=="soporte"` de mayor `hasta`, techo = `tipo=="resistencia"` de menor `desde`
(función `_pick_by_tipo` de `levels_estabilidad.py`); no se tocó por la restricción de cambios mínimos en app.js.
Causas residuales (diagnóstico con `NivelClaveTracker.motivos`): rupturas con cierre 5m (≈ 50 %), rival +30 %, 60 min sin tocar.

## 2. Pre-registro (escrito ANTES de correr; código `btcintel/research/levels_v2.py`)

- Datos: klines 1m Binance USD-M BTCUSDT 2020-12-01 … 2026-11-30 (caché `data/hist/levels_bt_BTCUSDT.npz`).
  Confirmatorio solo BTC. ETH: réplica descriptiva (sin redondos).
- Partición: descubrimiento = T < 2026-06-01 UTC; **holdout = 2026-06-01 … 2026-11-30 (últimos 6 meses)**, se mira una vez.
- Fotos: cada hora en punto T. Sin huecos en [T−240, T+180] min. Todo causal (velas 1m cerradas ≤ T).
- Escala: σ1m = desv. típica de los log-retornos 1m de las 240 velas previas; unidad u = c(T)·σ1m·√60 (movimiento esperado en
  1 h). Para horizontes h: u_h = c(T)·σ1m·√h. Niveles admitidos a distancia d = |L − c(T)|/u ∈ [0.25, 2.0].
- Tipos (9; ambos lados juntos): `max_min_dia_ant` (máx/mín día UTC anterior), `max_min_semana` (máx/mín de la semana en
  curso hasta T, lunes 00 UTC, como key_levels), `apertura_dia`, `apertura_semana`, `redondo` (múltiplos de 500 y 1000),
  `poc_dia_ant`, `vah_val_dia_ant`, `hvn_dia_ant` (perfil de volumen del día anterior, `levels.volume_profile`, tick
  ≈ 0.01 % del precio), `swing_1h` / `swing_4h` (fractal n=2 sobre velas 1h/4h completas, confirmado al cerrar la 2.ª vela
  posterior; últimos 3 máximos y 3 mínimos confirmados en 7 d / 30 d). Total: 10 tipos (swing en 2).
- Control aleatorio emparejado (principal): por cada nivel real (T, lado, d) se toma T' al azar entre fotos de la MISMA hora
  del día a 1-7 días de distancia (≠ T) y un nivel ficticio en c(T') ± d·u(T') del MISMO lado. Empareja distancia en sigmas,
  lado, hora y régimen cercano. Control de robustez: espejo en la misma foto (media de ±d·u, ambos lados).
- Propiedades (desde T; horizonte de búsqueda del toque 60 min):
  (a) **imán**: P(tocar L en 60 min). Efecto = tasa real − tasa control; se reporta ratio real/control.
  (b) **pausa**: tras el primer toque en k, rango (máx−mín) de las 15 velas k+1..k+15 en unidades u_15. Efecto = media real −
      control (negativo = el precio se frena al llegar).
  (c) **continuación**: primera vela 5m (alineada) que CIERRA al otro lado de L en los 120 min tras T; éxito = alcanza
      L ± 0.5·u más allá (en la dirección de la ruptura) antes de que otra vela 5m cierre de vuelta del lado original; horizonte
      120 min tras la ruptura; sin resolver se excluye (n reportado). Efecto = tasa real − control.
  (d) **reacción**: tras el primer toque en k, máx |precio − L| en k+1..k+30 en unidades u_30 (magnitud, no dirección).
      Efecto = media real − control.
- Estadística: bootstrap por bloques de día (2000 réplicas, días del real y su control remuestreados juntos); p bilateral
  normal con el error típico bootstrap. Bonferroni sobre 10 tipos × 4 propiedades = 40 pruebas: **α = 0.05/40 = 0.00125**.
- Walk-forward: el efecto se calcula por año en descubrimiento (2021…2025, 2026-H1).
- **Criterio de validado** (todo a la vez): (1) holdout p < 0.00125; (2) mismo signo en descubrimiento con p < 0.05 y en ≥ 4
  de 6 periodos anuales; (3) mismo signo con el control espejo en holdout; (4) tamaño práctico: |ratio − 1| ≥ 0.10;
  (5) n holdout ≥ 300 eventos reales. Solo cuentan para "importa" los sentidos imán > 1, pausa < 1, continuación > 1,
  reacción > 1; un efecto significativo en sentido contrario se registra como negativo y no da peso.
- Uso en el producto: tipo validado → +0.15 de puntuación (fijo, a priori) en `levels._nk_cands` y campo
  `estadistica = {propiedad, texto, n, ic}` con cifras del HOLDOUT (`btcintel/validated/niveles_v2.json`). Si ninguno pasa,
  `validados = {}` y no se muestra nada.
- Limitaciones declaradas: resolución 1m (sin orden intravela); el control con T' distinto no reproduce la densidad de
  niveles reales; los niveles de un mismo día se repiten cada hora (por eso bloques de día).

## 3. Resultados
Corrida 2026-12-10: `python3 -m btcintel.research.levels_v2 --symbol BTCUSDT` (≈ 15 min) y `--symbol ETHUSDT`.
Eventos BTC (todas las fotos): HVN 225 473, redondos 107 449, swing 1h 112 883, swing 4h 49 241, VAH/VAL 32 770, apertura día
24 437, máx/mín día ant 20 916, POC 18 438, máx/mín semana 14 844, apertura semana 9 554.
Aviso honesto: antes de la corrida completa se probó el código sobre los últimos 90 días (dentro del holdout) y se imprimieron
8 cifras de holdout (máx/mín día ant y semana); no se cambió ningún parámetro después.

**Único validado (BTC): `max_min_semana` · continuación.** Tras un cierre 5m al otro lado del máx/mín de la semana en curso,
el precio sigue ≥ 0.5 u en esa dirección antes de volver en 66.6 % de los casos vs 55.4 % en un nivel al azar emparejado:
ratio **1.20, IC95 [1.08, 1.34], p = 7.2e-4 < 0.00125, n = 416 rupturas (130 días) en holdout**. Descubrimiento 67.2 % vs
54.5 % (n = 3 997, p = 5e-27), positivo en los 6 periodos, espejo 1.06 (mismo signo). Réplica ETH: mismo signo pero NO
significativa en holdout (1.10, IC95 [0.97, 1.27], p = 0.15, n = 344; descubrimiento 1.22, p = 8e-27).
→ `btcintel/validated/niveles_v2.json`; `levels._nk_cands` suma +0.15 a "Máx/Mín semana" y expone
`estadistica = {"propiedad": "continuación", "texto": "si cierra 5m al otro lado, sigue 1.20× más que tras romper un nivel al azar", "n": 416, "ic": [1.084, 1.343]}`.

Holdout BTC (ratio real/control, p; ✔ = criterio cumplido salvo p):

| Tipo | imán | pausa (rango 15m) | continuación | reacción (30m) |
|---|---|---|---|---|
| máx/mín día ant | 1.00 (p 1.0) | 1.16 (2e-3) | 1.09 (0.12) | 1.11 (0.05) |
| máx/mín semana | 1.01 (0.89) | **1.22 (8e-5) sentido contrario** | **1.20 (7e-4) ✔** | 1.16 (2.4e-3) |
| apertura día | 0.95 (0.22) | 0.97 (0.40) | 0.97 (0.54) | 0.97 (0.46) |
| apertura semana | 0.83 (0.014) | 0.90 (0.20) | 0.99 (0.86) | 0.90 (0.21) |
| redondo 500/1000 | 0.95 (0.014) | 0.97 (0.28) | 1.00 (0.97) | 0.99 (0.64) |
| POC día ant | 1.05 (0.28) | 0.99 (0.85) | 0.92 (0.18) | 1.00 (0.97) |
| VAH/VAL día ant | 1.02 (0.60) | 0.97 (0.41) | 1.03 (0.51) | 1.01 (0.91) |
| HVN día ant | 0.96 (0.10) | 0.96 (0.04) | 0.97 (0.18) | 0.98 (0.44) |
| swing 1h | 0.97 (0.23) | 1.06 (0.02) | 1.06 (0.014) | 1.01 (0.73) |
| swing 4h | 0.95 (0.12) | 1.03 (0.38) | 1.07 (0.12) | 1.03 (0.49) |

Negativos registrados (con cifras arriba):
- **Imán: ningún tipo** se toca más que un nivel al azar a la misma distancia en sigmas; redondos y apertura semanal se tocan
  MENOS (descubrimiento redondos 0.92, p 1e-36). Los números redondos no atraen.
- **Pausa: ningún tipo frena al precio en holdout.** En descubrimiento POC/HVN/apertura día sí (0.89-0.91, p < 1e-11) pero no
  se sostiene en holdout (0.96-0.99) → no se usa. Máx/mín semana y día ant hacen lo CONTRARIO: el rango tras tocarlos es 16-22 %
  MAYOR (expansión), significativo en BTC (semana p 8e-5) y ETH (1.28, p 6e-5); como el sentido pre-registrado de "importa"
  era pausa < 1, no da peso. Coherente con la continuación: los extremos semanales disparan movimiento, no lo frenan.
- Reacción: máx/mín semana 1.16 (p 2.4e-3) y día ant 1.11 no pasan Bonferroni en holdout.
- ETH: 0 validados (sin redondos).
Conclusión: solo el máx/mín de la semana en curso "importa" con evidencia de holdout, y por continuación tras ruptura (no por
rebote ni imán). La `fuerza` heurística del resto sigue sin respaldo estadístico.
