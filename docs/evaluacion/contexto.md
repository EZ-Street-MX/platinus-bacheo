# Evaluación sintética de oclusiones

Semilla 67; GSD 0.2 m; áreas en m². Las métricas se calculan sobre la cuadrícula de verdad.
El TP inferido exige calzada real y oclusión. El FP inferido queda fuera de la calzada.
El FN es área real ausente del total. El agregado usa sumas de área y micro-IoU.

| Modelo | Escena | Verdad | Directo | Inferido | Total | Incierto | TP inferido | FP inferido | FN | IoU | Error % |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| clasico | recta_limpia | 960.000 | 959.840 | 0.000 | 959.840 | 0.000 | 0.000 | 0.000 | 0.160 | 1.000 | -0.017 |
| clasico | sombras_arbol | 960.000 | 960.600 | 0.000 | 960.600 | 0.000 | 0.000 | 0.000 | 0.160 | 0.999 | 0.062 |
| clasico | sombra_edificio | 960.000 | 960.320 | 0.000 | 960.320 | 0.000 | 0.000 | 0.000 | 0.160 | 0.999 | 0.033 |
| clasico | sombras_postes | 960.000 | 960.520 | 0.000 | 960.520 | 0.000 | 0.000 | 0.000 | 0.160 | 0.999 | 0.054 |
| clasico | sombra_puente | 960.000 | 765.200 | 0.000 | 765.200 | 334.720 | 0.000 | 0.000 | 196.920 | 0.793 | -20.292 |
| clasico | vehiculos | 960.000 | 859.440 | 0.000 | 859.440 | 0.000 | 0.000 | 0.000 | 100.560 | 0.895 | -10.475 |
| clasico | follaje | 960.000 | 737.520 | 0.000 | 737.520 | 0.000 | 0.000 | 0.000 | 222.520 | 0.768 | -23.175 |
| clasico | curva_cruce | 1022.080 | 1037.160 | 0.000 | 1037.160 | 0.000 | 0.000 | 0.000 | 0.200 | 0.985 | 1.475 |
| clasico | curva_t | 969.680 | 977.600 | 0.000 | 977.600 | 0.000 | 0.000 | 0.000 | 0.160 | 0.992 | 0.817 |
| clasico | camellon | 960.000 | 959.720 | 0.000 | 959.720 | 0.000 | 0.000 | 0.000 | 0.480 | 0.999 | -0.029 |
| clasico | ensanche_estacionamiento | 1003.000 | 1095.360 | 0.000 | 1095.360 | 0.000 | 0.000 | 0.000 | 49.040 | 0.834 | 9.208 |
| clasico | tonos_concreto | 816.000 | 814.960 | 0.000 | 814.960 | 0.000 | 0.000 | 0.000 | 1.040 | 0.999 | -0.127 |
| clasico | Agregado | 11490.760 | 11088.240 | 0.000 | 11088.240 | 334.720 | 0.000 | 0.000 | 571.560 | 0.936 | -3.503 |

El contextual aún no estaba conectado; solo se evaluó el segmentador clásico.

Las cifras del banco sintético no acreditan precisión en campo.
