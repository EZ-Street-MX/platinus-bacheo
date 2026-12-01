# Evaluación sintética de oclusiones

Semilla 67; GSD 0.2 m; áreas en m² sobre la cuadrícula de verdad.
El TP inferido exige calzada real y oclusión. El FP inferido queda fuera de la calzada.
El FN es área real ausente del total. El agregado usa sumas de área y micro-IoU.

| Modelo | Escena | Verdad | Directo | Inferido | Total | Incierto | TP inferido | FP inferido | FN | IoU | Error % |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| clasico | recta_limpia | 960.000 | 959.840 | 0.000 | 959.840 | 0.000 | 0.000 | 0.000 | 0.160 | 1.000 | -0.017 |
| clasico | sombras_arbol | 960.000 | 960.600 | 0.000 | 960.600 | 0.000 | 0.000 | 0.000 | 0.160 | 0.999 | 0.062 |
| clasico | sombra_edificio | 960.000 | 960.320 | 0.000 | 960.320 | 0.000 | 0.000 | 0.000 | 0.160 | 0.999 | 0.033 |
| clasico | sombras_postes | 960.000 | 960.520 | 0.000 | 960.520 | 0.000 | 0.000 | 0.000 | 0.160 | 0.999 | 0.054 |
| clasico | sombra_puente | 960.000 | 800.800 | 0.000 | 800.800 | 0.000 | 0.000 | 0.000 | 194.480 | 0.769 | -16.583 |
| clasico | vehiculos | 960.000 | 908.760 | 0.000 | 908.760 | 0.000 | 0.000 | 0.000 | 51.240 | 0.947 | -5.337 |
| clasico | follaje | 960.000 | 786.280 | 0.000 | 786.280 | 0.000 | 0.000 | 0.000 | 173.800 | 0.819 | -18.096 |
| clasico | curva_cruce | 1022.080 | 1274.960 | 0.000 | 1274.960 | 0.000 | 0.000 | 0.000 | 0.160 | 0.801 | 24.742 |
| clasico | curva_t | 969.680 | 1108.360 | 0.000 | 1108.360 | 0.000 | 0.000 | 0.000 | 0.160 | 0.875 | 14.302 |
| clasico | camellon | 960.000 | 959.760 | 0.000 | 959.760 | 0.000 | 0.000 | 0.000 | 0.480 | 0.999 | -0.025 |
| clasico | ensanche_estacionamiento | 1003.000 | 1366.840 | 0.000 | 1366.840 | 0.000 | 0.000 | 0.000 | 0.600 | 0.733 | 36.275 |
| clasico | tonos_concreto | 816.000 | 814.960 | 0.000 | 814.960 | 0.000 | 0.000 | 0.000 | 1.040 | 0.999 | -0.127 |
| clasico | estacionamiento_sombra | 960.000 | 1373.560 | 0.000 | 1373.560 | 0.000 | 0.000 | 0.000 | 49.240 | 0.640 | 43.079 |
| clasico | paralelas_sombra | 960.000 | 729.960 | 0.000 | 729.960 | 0.000 | 0.000 | 0.000 | 231.120 | 0.758 | -23.963 |
| clasico | interseccion_hueco | 960.000 | 1092.080 | 0.000 | 1092.080 | 0.000 | 0.000 | 0.000 | 110.480 | 0.706 | 13.758 |
| clasico | isla_hueco | 918.000 | 864.120 | 0.000 | 864.120 | 0.000 | 0.000 | 0.000 | 93.600 | 0.861 | -5.869 |
| clasico | Agregado | 15288.760 | 15921.720 | 0.000 | 15921.720 | 0.000 | 0.000 | 0.000 | 907.040 | 0.855 | 4.140 |
| contextual | recta_limpia | 960.000 | 959.840 | 0.000 | 959.840 | 0.000 | 0.000 | 0.000 | 0.160 | 1.000 | -0.017 |
| contextual | sombras_arbol | 960.000 | 959.840 | 0.000 | 959.840 | 0.000 | 0.000 | 0.000 | 0.160 | 1.000 | -0.017 |
| contextual | sombra_edificio | 960.000 | 959.840 | 0.000 | 959.840 | 0.000 | 0.000 | 0.000 | 0.160 | 1.000 | -0.017 |
| contextual | sombras_postes | 960.000 | 959.840 | 0.000 | 959.840 | 0.000 | 0.000 | 0.000 | 0.160 | 1.000 | -0.017 |
| contextual | sombra_puente | 960.000 | 765.520 | 194.240 | 959.760 | 0.000 | 194.240 | 0.000 | 0.240 | 1.000 | -0.025 |
| contextual | vehiculos | 960.000 | 908.760 | 42.840 | 951.480 | 0.000 | 41.440 | 0.000 | 8.520 | 0.991 | -0.888 |
| contextual | follaje | 960.000 | 786.200 | 173.560 | 959.640 | 0.000 | 173.520 | 0.000 | 0.360 | 1.000 | -0.038 |
| contextual | curva_cruce | 1022.080 | 1020.000 | 0.000 | 1020.000 | 0.000 | 0.000 | 0.000 | 3.360 | 0.995 | -0.204 |
| contextual | curva_t | 969.680 | 970.960 | 0.000 | 970.960 | 0.000 | 0.000 | 0.000 | 0.080 | 0.999 | 0.132 |
| contextual | camellon | 960.000 | 959.520 | 0.000 | 959.520 | 0.000 | 0.000 | 0.000 | 0.480 | 1.000 | -0.050 |
| contextual | ensanche_estacionamiento | 1003.000 | 1041.760 | 0.000 | 1041.760 | 72.880 | 0.000 | 0.000 | 81.360 | 0.821 | 3.864 |
| contextual | tonos_concreto | 816.000 | 814.960 | 0.000 | 814.960 | 0.000 | 0.000 | 0.000 | 1.040 | 0.999 | -0.127 |
| contextual | estacionamiento_sombra | 960.000 | 910.760 | 49.080 | 959.800 | 0.000 | 49.080 | 0.000 | 0.200 | 1.000 | -0.021 |
| contextual | paralelas_sombra | 960.000 | 728.880 | 230.400 | 959.280 | 0.000 | 230.400 | 0.000 | 0.720 | 0.999 | -0.075 |
| contextual | interseccion_hueco | 960.000 | 849.520 | 0.000 | 849.520 | 110.320 | 0.000 | 0.000 | 110.480 | 0.885 | -11.508 |
| contextual | isla_hueco | 918.000 | 843.080 | 0.000 | 843.080 | 93.520 | 0.000 | 0.000 | 93.600 | 0.880 | -8.161 |
| contextual | Agregado | 15288.760 | 14439.280 | 690.120 | 15129.120 | 276.720 | 688.680 | 0.000 | 301.080 | 0.971 | -1.044 |

Las cifras del banco sintético no acreditan precisión en campo.

## Multitemporal (sintético)

Semilla 67; GSD 0.2 m. Segunda fecha: escena `vehiculos` (otros oclusores),
desplazada (dx, dy) conocido. Verdad = máscara de la escena de referencia.
Ambas fechas comparten semilla de ruido (con ruido independiente la fase no fija el registro
en escenas sin textura). 'Fecha usada' = aportó píxeles; con 2 m de desplazamiento no se combina.
El caso `vehiculos` repite los mismos oclusores en ambas fechas: nada que recuperar.
No hay segunda fecha real disponible: son cifras sintéticas, no precisión de campo.

| Caso | Desp. (m) | Modo | Fecha usada | Recuperado | Directo | Inferido | Incierto | Total | Error % | IoU |
|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|
| follaje | 0.00 | una fecha | no | 0.0 | 786.2 | 173.6 | 0.0 | 959.6 | -0.04 | 0.9996 |
| follaje | 0.00 | dos fechas | sí | 159.6 | 946.2 | 13.6 | 0.0 | 959.8 | -0.02 | 0.9998 |
| follaje | 0.50 | una fecha | no | 0.0 | 786.2 | 173.6 | 0.0 | 959.6 | -0.04 | 0.9996 |
| follaje | 0.50 | dos fechas | sí | 159.6 | 946.2 | 13.6 | 0.0 | 959.8 | -0.02 | 0.9998 |
| follaje | 2.00 | una fecha | no | 0.0 | 786.2 | 173.6 | 0.0 | 959.6 | -0.04 | 0.9996 |
| follaje | 2.00 | dos fechas | no | 0.0 | 786.2 | 173.6 | 0.0 | 959.6 | -0.04 | 0.9996 |
| sombra_puente | 0.00 | una fecha | no | 0.0 | 765.5 | 194.2 | 0.0 | 959.8 | -0.03 | 0.9998 |
| sombra_puente | 0.00 | dos fechas | sí | 181.9 | 947.5 | 12.3 | 0.0 | 959.8 | -0.03 | 0.9998 |
| sombra_puente | 0.50 | una fecha | no | 0.0 | 765.5 | 194.2 | 0.0 | 959.8 | -0.03 | 0.9998 |
| sombra_puente | 0.50 | dos fechas | sí | 181.9 | 947.5 | 12.3 | 0.0 | 959.8 | -0.03 | 0.9998 |
| sombra_puente | 2.00 | una fecha | no | 0.0 | 765.5 | 194.2 | 0.0 | 959.8 | -0.03 | 0.9998 |
| sombra_puente | 2.00 | dos fechas | no | 0.0 | 765.5 | 194.2 | 0.0 | 959.8 | -0.03 | 0.9998 |
| vehiculos | 0.00 | una fecha | no | 0.0 | 908.8 | 42.8 | 0.0 | 951.5 | -0.89 | 0.9911 |
| vehiculos | 0.00 | dos fechas | no | 0.0 | 908.8 | 42.8 | 0.0 | 951.5 | -0.89 | 0.9911 |
| vehiculos | 0.50 | una fecha | no | 0.0 | 908.8 | 42.8 | 0.0 | 951.5 | -0.89 | 0.9911 |
| vehiculos | 0.50 | dos fechas | no | 0.0 | 908.8 | 42.8 | 0.0 | 951.5 | -0.89 | 0.9911 |
| vehiculos | 2.00 | una fecha | no | 0.0 | 908.8 | 42.8 | 0.0 | 951.5 | -0.89 | 0.9911 |
| vehiculos | 2.00 | dos fechas | no | 0.0 | 908.8 | 42.8 | 0.0 | 951.5 | -0.89 | 0.9911 |
