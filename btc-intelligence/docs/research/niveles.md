# ¿Los niveles clave (`levels.key_levels`) hacen reaccionar al precio más que niveles al azar?

## Pre-registro (escrito ANTES de correr; código `btcintel/research/levels_bt.py`)
- Datos: klines 1m Binance USD-M BTCUSDT y ETHUSDT, 2020-12 a 2026-11 (data/hist/klines/1m).
- Fotos de niveles cada 60 min (en cierres de 15m múltiplos de 60): `key_levels` con solo velas 1m cerradas <= T (ventana 36 d). Sin look-ahead.
- Evento: primer toque (high>=nivel o low<=nivel) en los 60 min siguientes a la foto, para niveles a 0.25-3 ATR15m (ATR14 de 15m cerradas) del cierre en T. Dedup por (precio, vela de toque).
- Resultado (desde el toque, horizonte 24 h): REBOTE = precio se aleja >= 0.5 ATR del nivel en contra del cruce antes de cruzarlo >= 0.5 ATR; RUPTURA = al revés (misma vela ambos => ruptura). Sin resolver: excluido de la tasa, se reporta n. Pausa = fracción de los 60 min siguientes con cierre a <= 0.1 ATR del nivel.
- Control pareado: por cada nivel real, un nivel a la misma |distancia| en ATR del precio con lado al azar (misma foto, misma ventana); hereda fuerza/fuente del par. Segundo control: solo números redondos (subconjunto "solo_redondos" vs su control).
- Métrica: tasa de rebote real - control, IC95 por bootstrap en bloques de día (2000 réplicas), p bilateral bootstrap.
- Pruebas CONFIRMATORIAS (Bonferroni m=4, alfa=0.0125): (1) fuerza_alta vs control en BTC; (2) ídem en ETH; (3) solo_redondos vs control en BTC; (4) fuerza_alta vs fuerza_baja en BTC (solo diferencia puntual de las dos diferencias vs control; descriptivo, sin p). Todo lo demás (terciles medio/bajo, por fuente, por año, pausa) es exploratorio, sin p ajustado.
- Terciles de `strength` = cuantiles 1/3 y 2/3 de los eventos reales de cada símbolo (la fuerza es discreta: pueden quedar terciles desiguales).
- Criterio de "reacciona más": diferencia > 0, IC95 excluye 0, p < 0.0125 en BTC y ETH, y mismo signo en la mayoría de años.
- Limitaciones declaradas: 1m no da el orden intravela (ambos cumplidos => ruptura); niveles de foto pueden ser de hasta 60 min; eventos solapados (por eso bloques de día).

## Resultados (corrida 2026-12-09; `python3 -m btcintel.research.levels_bt`, fotos cada 60 min, 2000 bootstraps; ~13 min/símbolo)
Eventos: BTC 482 275, ETH 250 661 (primeros toques de niveles reales, 0.25-3 ATR15m). Tasa de rebote = rebotes/(rebotes+rupturas); no hubo "sin resolver" a 24 h.

| Prueba (confirmatoria, alfa Bonferroni 0.0125) | n real | rebote real | control | dif | IC95 | p |
|---|---|---|---|---|---|---|
| 1 BTC fuerza_alta | 277 760 | 0.486 | 0.515 | -0.029 | [-0.032, -0.027] | 0.0005 |
| 2 ETH fuerza_alta | 88 250 | 0.473 | 0.504 | -0.032 | [-0.035, -0.028] | 0.0005 |
| 3 BTC solo_redondos | 31 603 | 0.457 | 0.492 | -0.036 | [-0.041, -0.030] | 0.0005 |
| 4 BTC alta vs baja | - | dif alta -0.029 vs dif baja -0.027 | | -0.002 | descriptivo | - |

Ninguna prueba cumple el criterio: la diferencia es NEGATIVA (los niveles reales rebotan ~3 pp MENOS que el control), significativa pero pequeña, con el mismo signo en los 7 años (2020-2026) y en BTC y ETH, en todas las fuentes y en todos los terciles. No hay gradiente por fuerza (alta -0.029, media -0.016 con n=1750, baja -0.027 en BTC; ETH -0.032/-0.030/-0.030). Pausa (tiempo cerca del nivel 60 min tras el toque): diferencia +0.004 (despreciable). Por fuente (exploratorio) la mayoría -0.025 a -0.047; máx/mín del día/semana/mes y redondos son los que menos rebotan (0.42-0.46 vs ~0.50 de HVN/POC).

Desviaciones / avisos (honestos):
- En BTC la `strength` satura en 1.0 (confluencia): terciles [0.9, 1.0]; se definió alta = strength >= q2, media = estrictamente entre, baja <= q1 (BTC: "media" casi vacía). La fuerza heurística no discrimina.
- El control al azar no tiene el agrupamiento de niveles reales (HVN = 54 % de los eventos, muchos niveles a < 0.5 ATR entre sí). Un vecino cercano más allá del nivel cuenta como "ruptura", lo que puede explicar parte del -3 pp (sesgo estructural, no calidad del nivel). Control adicional POST-HOC (exploratorio, NO pre-registrado): mismo conjunto de niveles desplazado 0.3-1 ATR (conserva densidad) da +0.08 a favor del real, pero su distribución de distancias NO está pareada, así que no se usa como conclusión. Pendiente (si se quiere cerrar): control con agrupamiento y distancias pareadas (re-muestrear precios de niveles de otros días escalados).
- Resolución 1m: sin orden intravela (ambos cumplidos => ruptura, pesimista para el nivel). X=Y=0.5 ATR y H=24 h fijados a priori, sin barrido.

Conclusión: con esta métrica NO hay evidencia de que los niveles de `key_levels` (ni los de mayor fuerza) hagan rebotar el precio más que niveles al azar; la tasa de rebote real ronda 49 % (≈ moneda al aire). No debe presentarse la fuerza como probabilidad de rebote.

## Propuesta de UI (sin cablear)
Mostrar, junto a cada nivel, la tasa histórica REAL medida con esta misma definición: "rebote 48.6 % (n = 277 760 toques, BTC 2020-2026, IC95 48.4-48.8 %) vs 51.5 % al azar" por tercil de fuerza, con n y fecha de cálculo, calculada offline (`levels_bt.run`) y guardada en un JSON versionado que la app lee; sin n suficiente (< 1000) mostrar "sin datos". Con los resultados actuales la etiqueta correcta sería "sin ventaja frente al azar": conviene mostrarla así (o no mostrar fuerza como probabilidad) hasta que un cambio de definición de nivel supere el control.
