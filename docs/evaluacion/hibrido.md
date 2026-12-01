# Evaluación del modo híbrido (Periférico Sur, ortofoto OAM)

**Qué mide:** consistencia del modo híbrido con la medición automática v5.1 sobre la misma imagen. **No mide exactitud de campo**: los puntos de control simulados salen de la propia medición por imagen y la referencia es esa misma medición (no es verdad de terreno). No se afirma ningún porcentaje de precisión.

- Imagen: `data/oam/akiwik.tif` (OAM 5e223b4e50259f000541fc3c, CC BY 4.0, 2020-01-17). Vialidad: Periférico Sur.
- Referencia: bordes v5.1 en estaciones fiable/interpolado cada 2 m. Estaciones por calzada: AB1: 22, BA1: 8, ENL1: 0, ENL2: 0 (tramo cubierto ≈ 60 m en total; la imagen cubre poco corredor y muchos bordes son 'incierto').
- Área de referencia (asfalto v5.1 dentro de las franjas de estaciones): 850 m². Total v5.1 de toda la imagen: 13,379 m² (incierto 1,510 m²).
- Medición automática v5.1: 0.1 s (resultado en caché; al calcularla tardó ≈99 s el 2026-12-01); el modo híbrido no procesa imagen (ver columna Cómputo para el híbrido).
- Los puntos de control se toman de las estaciones de referencia más cercanas a la posición simulada; las estaciones usadas como punto tienen error 0 por construcción (sesgo favorable, de ahí 'consistencia').

| Escenario | Puntos | Puntos/km cubierto | Área vs automático (%) | Dist. borde media (m) | Dist. borde p90 (m) | Cómputo (ms) |
|---|---:|---:|---:|---:|---:|---:|
| estimado (sin puntos) | 0 | 0.0 | -49.6 | 4.44 | 8.49 | 65 |
| mínimos propuestos (los que caen en lo cubierto) | 4 | 66.7 | -9.5 | 1.45 | 7.62 | 77 |
| extremos de lo cubierto (2 por calzada) | 4 | 66.7 | +7.8 | 0.38 | 0.92 | 56 |
| cada 200 m | 3 | 50.0 | +15.9 | 1.15 | 8.01 | 30 |
| cada 100 m | 3 | 50.0 | +15.9 | 1.15 | 8.01 | 25 |
| cada 50 m | 4 | 66.7 | +6.2 | 0.29 | 0.61 | 30 |
| cada 25 m | 5 | 83.3 | +4.6 | 0.18 | 0.61 | 30 |

Área vs automático = (híbrido − v5.1) / v5.1 sobre las mismas franjas; distancias = |borde híbrido − borde v5.1| (izq. y der.) en todas las estaciones de referencia. Parámetros HIB_* de `config.py`: heurística, calibrar.

**Lectura (con cautela):** la imagen solo da estaciones fiables en un tramo muy corto, por lo que las cifras son anecdóticas, no estadísticas. Sí muestran que (1) el supuesto `lanes`×ancho de carril subestima mucho el ancho real en este tramo (el eje OSM además no está centrado: izquierda y derecha difieren hasta 6 m, de ahí L y R independientes); (2) con puntos de control el borde se acerca a la imagen (p90 < 1 m con puntos cada ≤ 50 m dentro del tramo cubierto); (3) con puntos más separados que la variación real del ancho, la interpolación puede sobrestimar. El cómputo del híbrido es de decenas de ms frente a ~100 s de la imagen.

Para medir exactitud se necesita una referencia independiente (medición de campo o trazo humano), ver `docs/VALIDACION.md`.
