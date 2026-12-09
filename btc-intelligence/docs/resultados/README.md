# Resultados con datos reales de Binance

Ejecución del 9 de diciembre de 2026 sobre la revisión
`075ebb39e46a2abdedf2d02fb45899b82956d4a1`. Se usaron velas mensuales
de BTCUSDT perpetuo USDⓈ-M, de mayo a noviembre de 2026 inclusive, en UTC.
La fuente fue el [archivo público de Binance](https://data.binance.vision/?prefix=data/futures/um/monthly/klines/BTCUSDT/).

Se verificaron siete archivos por intervalo, con velas consecutivas sin
duplicados ni huecos. El histórico contiene 308 160 velas de 1 min, 61 632
de 5 min y 20 544 de 15 min. El costo modelado fue de 10 puntos base por
ida y vuelta (4 de comisión y 1 de deslizamiento por lado). Se conservaron
las reglas y los umbrales de la revisión evaluada.

Ejecutado desde `btc-intelligence/`:

```sh
python -m btcintel.backtest --months 2026-05 2026-06 2026-07 2026-08 2026-09 2026-10 2026-11 --asistente
python -m btcintel.learn --months 2026-05 2026-06 2026-07 2026-08 2026-09 2026-10 2026-11 --horizons 5m 15m 1h
```

[Informe del backtest](backtest_report.json) · [Informe de pesos aprendidos](weights.json)

Las simulaciones del asistente usan velas cerradas para construir señales y
velas de 1 minuto para simular las ejecuciones. La comparación aleatoria
conserva los puntos de entrada y salida y cambia la dirección. El estudio
cubre las evidencias disponibles en velas. La contribución histórica del
libro, el interés abierto y las liquidaciones queda sin medir.

El simulador ejecuta cada entrada a la apertura de la vela siguiente, pero
el plan y el stop a punto de equilibrio usan el precio del cierre en el que
se tomó la decisión. Cuando la apertura difiere de ese cierre, cambia la
relación entre la entrada ejecutada y los niveles del plan. La regla que
da prioridad al stop si una vela toca ambos niveles también puede elegirlo
cuando la apertura ya cruzó el objetivo. La referencia aleatoria conserva
salidas que dependieron de la dirección original. Su p-valor corresponde
a esa comparación condicional.

## Asistente y señales de horizonte fijo

El asistente cerró 1 036 operaciones simuladas. El neto medio fue de
−10,994 bps por operación y el 28,57 % de las operaciones terminó con un
neto positivo. La referencia aleatoria obtuvo −10,051 bps por operación
y la prueba unilateral produjo `p = 0,7331`. El asistente tuvo cero bloques
netos positivos de seis; bajo los criterios del proyecto queda «En prueba».
El promedio bruto fue de aproximadamente −0,994 bps por operación, antes
de restar el costo modelado de 10 bps.

| Señal de horizonte fijo | Operaciones fuera de muestra | Neto medio (bps) | p frente al azar |
|---|---:|---:|---:|
| 5 min | 44 429 | −10,209 | 1,0000 |
| 15 min | 8 251 | −10,149 | 0,7133 |
| 1 h | 1 018 | −9,528 | 0,3933 |

Los totales acumulados del JSON suman retornos por operación. Pueden
superar el 100 % en magnitud y deben interpretarse como sumas aritméticas.

## Pesos aprendidos

El procedimiento walk-forward rechazó los tres modelos (`usar: false`).

| Horizonte | Muestras fuera de muestra | Log-loss del modelo | Log-loss de la base | Operaciones del modelo | Neto por muestra (bps) |
|---|---:|---:|---:|---:|---:|
| 5 min | 52 758 | 0,69239 | 0,69240 | 0 | 0 |
| 15 min | 17 496 | 0,69209 | 0,69193 | 40 | −0,018 |
| 1 h | 4 320 | 0,69306 | 0,69200 | 0 | 0 |

La diferencia de log-loss a 5 min no fue significativa (`p = 0,4908`).
A 15 min y a 1 h el log-loss fue peor que el de la base. A 15 min las 40
operaciones del modelo perdieron 8,04 bps netos por operación en promedio.
