---
name: geometria-precision
description: Cálculos geométricos de alta precisión (áreas, longitudes, buffers de ancho variable, uniones sin doble conteo, tolerancias) con Shapely 2/pyproj. Usar al calcular m², longitudes, anchos o al validar geometrías.
---

# Geometría de alta precisión

1. **Proyectar antes de medir** (EPSG:32612). Validar con área geodésica `pyproj.Geod(ellps="WGS84").geometry_area_perimeter()`; diferencia esperada pequeña — si no, hay error de CRS.
2. **Sin doble conteo**: `shapely.unary_union` de todos los polígonos de rodamiento antes de `area`; restar exclusiones con `difference` sobre la unión.
3. **Ancho variable**: segmentar el eje en tramos (p. ej. cada 5–10 m) y aplicar buffer por tramo con `cap_style="flat"`, `join_style="mitre"`; unir. O medir ancho real como distancia entre bordes perpendiculares al eje.
4. **Curvas**: densificar (`shapely.segmentize`) antes de buffer/offset para no perder área en arcos.
5. **Validez**: `make_valid`, eliminar astillas (`area < ε`), `set_precision` con rejilla explícita (p. ej. 0.01 m) documentada.
6. Usar `float64`; acumular sumas con `math.fsum`. Redondear solo en la salida (2 decimales m²).
7. Toda función geométrica lleva prueba con caso analítico conocido (rectángulo, anillo, sector circular) y tolerancia explícita.
