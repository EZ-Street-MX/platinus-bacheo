# Mapillary 3D (SfM) para ancho actual de calzada — PoC (2026-12-02)

## Veredicto
**Negativo con los datos de Mapillary tal cual**: la nube `sfm_cluster` NO fija el suelo y el ancho total no es medible desde
una sola secuencia en vías de doble calzada. **0 de 17 tramos de 50 m probados (8 Periférico + 9 Morelos) dan ancho total
medible** con criterio estricto (ambos bordes con no-calzada observada). No hay error contra INEGI 2010 que reportar (sin
cifras inventadas). Los GeoJSON `data/resultados/mapillary/<slug>_3d.geojson` salen vacíos a propósito (contrato respetado, 0 Features).

## Datos reales obtenidos (API `graph.mapillary.com`, token por env `MLY`, host CDN `scontent-ord5-1.xx.fbcdn.net` añadido al entorno)
| Vía | Imágenes ≤40 m del eje (2023+) | Con `sfm_cluster.url` | Clusters | Secuencias | Fechas |
|---|---|---|---|---|---|
| Periférico Sur (1.5 km OSM) | 219 | 175 | 59 | 9 | 100 % oct-2023 |
| Bulevar J. M. Morelos (5.4 km) | 2443 | 2380 | 119 | 11 | 100 % 2023 (nada 2024-26) |
Cobertura de metadatos ≈100 %, pero toda es una sola campaña de 2023; separación típica entre tomas ≈7 m (solo 2-3 vecinas a ≤14 m).

## Qué se probó (en orden) y por qué falló
1. **Nube SfM de Mapillary** (JSON OpenSfM: `cameras/shots/points/reference_lla`, ~1500 puntos por 28 tomas): ≤9 puntos en el
   campo de visión a <30 m y **0 sobre píxeles de calzada**; RANSAC de plano de suelo falló en 8/11 y las alturas salían 0.1-0.8 m
   (puntos del cofre/fachadas). El asfalto no tiene textura: el SfM no reconstruye el suelo. Las poses sí son buenas
   (restricción epipolar con poses SfM: 23/38 emparejamientos <3 px) y vienen en escala métrica (alineadas a GPS).
2. **Triangulación de textura de calzada** entre tomas vecinas (SIFT + poses conocidas): 0-2 emparejamientos en máscara `road`;
   0/19 imágenes con plano de suelo.
3. **Barrido de plano (plane sweep) h∈[0.8,4] m** con ZNCC de alta frecuencia entre tomas a 7 m: sin pico (|ZNCC|<0.02).
4. **Calibrar h_cam por consistencia multi-vista** (desacuerdo calzada/no-calzada entre tomas en celdas del suelo): decreciente
   monótono con h (artefacto de solape), sin mínimo; además cada PoC tuvo 1 sola secuencia (sin diversidad lateral).
Conclusión: sin altura de cámara h, el ancho escala ∝ h (±20 % para h∈1.2-1.8 m): igual que el método 2D; el 3D de Mapillary no la reduce.

## Qué sí quedó funcionando (reutilizable)
- `scripts/poc/mly3d_fetch.py` (metadatos por mosaicos bbox), `mly3d_prep.py` (selección ≤6 fotos/tramo, SfM, SegFormer-B2),
  `mly3d_fuse.py` (poses → rayos → suelo → celdas 0.3 m en UTM 32612, voto multi-foto, filas de 1 m, huecos por vehículos solo con
  evidencia bilateral, camellón como hueco ≥1.5 m, sentidos, h_cam=1.5 con rango 1.2-1.8 explícito, comparación con INEGI por tramo).
- Recursos medidos (4 CPU, sin GPU): SegFormer 6.8 s/imagen (2 hilos), RAM pico 2.9-3.0 GB, metadatos 12 s (Periférico) y 24 s (Morelos),
  fusión 3-5 s. ~530 imágenes/h por proceso; 2 procesos en paralelo.
- Limitación de geometría: HFOV ≈46° (f=1.17) → a 10 m solo ±4 m laterales; una secuencia por carril solo ve su calzada. En vías
  de 30-43 m totales (INEGI) el ancho total exige varias secuencias en distintas calzadas, que Mapillary no tiene aquí (1 secuencia por tramo).

## Siguiente paso recomendado (si se retoma)
- Usar Mapillary 2D (método del otro agente) y reportar rango por h_cam; o medir h_cam con una referencia independiente por secuencia
  (p. ej. ancho de carril conocido o OAM 2020) solo para validar. Medir ancho **por calzada** (no total) donde el run de calzada esté acotado.
- Probar secuencias de 2024-26 si aparecen (hoy no hay) y tomas más densas (<3 m) para triangular textura de asfalto.
Datos/modelos en `data/` (fuera de git); atribución Mapillary CC BY-SA 4.0.
