# Evaluación histórica de volatilidad HAR-RV

El 9 de diciembre de 2026 se evaluó el modelo HAR-RV con 308 160 velas de
1 minuto del perpetuo BTCUSDT USDⓈ-M de Binance, de mayo a noviembre de
2026 inclusive, en UTC. Son 61 632 bloques de 5 minutos. La serie cubre
cada minuto del período sin huecos ni duplicados. [Archivo público de Binance](https://data.binance.vision/?prefix=data/futures/um/monthly/klines/BTCUSDT/1m/)

Se usó el modelo de la revisión `0c26141`. Se repitió el cálculo con la
validación de continuidad y las métricas y coeficientes coincidieron.
Para reproducir el informe desde `btc-intelligence/`:

```sh
python -m btcintel.volmodel --months 2026-05 2026-06 2026-07 2026-08 2026-09 2026-10 2026-11 --out data/volmodel-evaluacion.json
```

| Horizonte | Pronósticos fuera de muestra | QLIKE HAR | QLIKE EWMA | p unilateral | Cobertura banda 80 % | Cobertura banda 95 % | Pasa |
|---|---:|---:|---:|---:|---:|---:|---|
| 5 min | 30 672 | 0,632874 | 0,657942 | 0,136821 | 80,71 % | 95,37 % | No |
| 15 min | 30 671 | 0,404000 | 0,455481 | 0,0000308 | 80,13 % | 95,02 % | Sí |
| 1 h | 30 667 | 0,355262 | 0,433108 | 0,0000351 | 79,87 % | 94,75 % | Sí |

Un QLIKE menor indica un mejor pronóstico de la varianza realizada. El
criterio vigente exige que HAR mejore a EWMA con `p < 0,05` y que ambas
bandas queden a un máximo de 3 puntos porcentuales de su cobertura nominal.
Los tres horizontes cumplieron la cobertura. A cinco minutos, la mejora
en QLIKE no fue significativa según la prueba del módulo. La condición
global exige que pasen los tres horizontes, por lo que el informe quedó
en `usar: false`.

Las bandas se evaluaron sobre la magnitud del movimiento entre cierres y su
cobertura corresponde al período observado. Los objetivos de 15 minutos
y una hora se solapan. El informe queda como evidencia histórica y no se
instaló como modelo en producción.

[Informe JSON completo](volatilidad-btcusdt-2026-05-a-2026-11.json).

Para calcular un pronóstico en vivo, el motor usa velas con operaciones
del último bloque cerrado y se abstiene si falta cobertura continua.
