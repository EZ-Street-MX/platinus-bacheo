# Sombra junto al bordillo: borde por escalón que no corta (v8s, APAGADO por omisión)

Fecha 2026-12-03. Código: `platinus/contexto.py` (`_firma_sombra`, `_escalones_lado`), constantes `SOMBRA_BORDE_*` en `config.py`,
activar con `PLATINUS_SOMBRA_BORDE=1` (motor etiquetado `v8s`; `data/resultados/v8s/`, 51 vías). Sin ajustar el umbral 0.08 ni
nada contra Mapillary/OAM; los parámetros son físicos (ver abajo).

## Lógica
Un escalón (|Δ brillo| > 0.08) cuya cara exterior tiene firma de sombra (RGB: luminancia < `SOMBRA_REL_MAX`=0.75 del interior,
croma max-min < 0.15, más azul relativo > 0.005 = luz de cielo) NO es borde si a <= N = 12 m (sombra de edificio ~7 m con sol >= 30°;
la ortofoto INEGI 2010 no trae fecha/hora de vuelo en el repo, no hay geometría solar) reaparece asfalto sostenido (brillo dentro de
0.08 del interior en las dos mitades de la ventana y croma igual) dentro de la cota (`w`); se sigue al siguiente escalón. Si no
reaparece: no corta y la estación-lado queda sin terminador (no fiable -> interpolada/incierta). Causa explícita `sombra`: NO
implementada como etiqueta aparte (cae en las causas de borde no fiable existentes). El límite MDS v7 se aplica después, igual.

## Cuantificación (estaciones-lado, cada 3 m; el diagnóstico se registra con `PLATINUS_SOMBRA_DIAG=archivo.jsonl`)
| Conjunto | 1.er escalón con firma de sombra | de ellos, reaparece asfalto (se salta) | sin reaparición (queda incierto) |
|---|---|---|---|
| 9 vías con tramos Mapillary >= 15 m (Colosio, Morelos, Navarrete, Encinas, Vildósola, Seri, Quintero, Río Sonora N/S) | 7 208 de ~51 600 (14.0 %) | 1 666 (3.2 %) | 5 542 (10.7 %) |
| 51 vías | 22 232 de ~170 400 (13.0 %) | 5 988 (3.5 %) | 16 244 (9.5 %) |
- Donde reaparece asfalto, v6/v7 habría cortado en r mediana 5.5 m con asfalto visible hasta w mediana 13.4 m (mediana de 6.9 m
  por lado perdidos). Es la firma buscada, pero es el 3 % de las estaciones, no la mayoría.
- Recortes (indicativos; 1 m/px, firma poco legible a ojo): `docs/evaluacion/casos_sombra/` (círculos: rojo = escalón, cian = w).
  Casos 1 (sombra visible en la banda este) es coherente; 3-5 no permiten confirmar a simple vista. No es validación independiente.
- No se separó a mano "sombra de edificio vs árbol"; la firma RGB no los distingue.

## Efecto en las métricas (v7 -> v8s; sin reajustar)
| Métrica | v7 | v8s |
|---|---|---|
| Mapillary, evaluación, >= 15 m (100 tramos, 5 vías): sesgo / MAE / % < 2 m | -2.30 / 7.20 / 9.0 | -2.20 / 7.41 / 9.0 |
| Mapillary, evaluación, 12-15 m (38) | -0.76 / 3.02 / 50.0 | -0.52 / 3.00 / 42.1 |
| Mapillary, evaluación, < 12 m (145) | +1.30 / 3.16 / 45.5 | +1.38 / 3.20 / 45.5 |
| Mapillary, evaluación, todas (283, 9 vías) | +0.92 / 4.57 / 33.2 | +1.05 / 4.66 / 32.2 |
| Incierto medio (ventana ±30 m), todas / >= 15 m | 4.6 % / 7.8 % | 5.5 % / 8.8 % |
| OAM Periférico Sur, estricta: IoU / precisión / recall / superficie | 0.666 / 0.878 / 0.734 / -16.4 % | 0.663 / 0.880 / 0.729 / -17.2 % |
| FP huellas banco (7 calles, evaluación) | 0.0 % (IC 0-0) | 0.0 % (IC 0-0) |
| Licitación Colosio (41 366 m²): error | +28.9 % | +29.2 % |
| Licitación Quiroga / Serna | -60.7 % / -44.8 % | -60.4 % / -44.5 % |
| 9 vías >= 15 m: medido+inferido / incierto (m²) | 1 249 336 / 377 123 | 1 261 647 / 431 868 (+1.0 % / +14.5 %) |

## Conclusión
Efecto físico real pero pequeño: no mejora de forma clara ninguna métrica (MAE >= 15 m y recall OAM empeoran levemente, el incierto
sube 14 % en las vías anchas, FP y licitación sin cambio). Sesgo -2.3 m en bulevares >= 15 m NO se explica por esta causa:
la sombra con reaparición afecta ~3 % de las estaciones y las sombras sin reaparición se dejan inciertas, no se recuperan.
**Se deja apagado** (`PLATINUS_SOMBRA_BORDE=0`; v7 intacto). Pendiente de causa del subconteo en >= 15 m: otras (límite MDS, banqueta
oscura, mediana de ancho robusto, saturación).
Pruebas: `tests/test_borde_escalon.py` (caso sintético del panel con RGB: no corta y queda incierto; con asfalto detrás: el borde
es el bordillo; oscuro neutro sigue siendo borde; apagado = comportamiento v6/v7).
