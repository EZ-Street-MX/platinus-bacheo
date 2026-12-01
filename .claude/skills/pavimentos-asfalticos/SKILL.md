---
name: pavimentos-asfalticos
description: Criterios de ingeniería civil para cuantificar carpeta asfáltica (m²) en vialidades urbanas. Usar al definir qué superficie se cuenta, exclusiones (camellones, banquetas, concreto hidráulico), intersecciones, curvas, anchos variables o generadores de obra.
---

# Pavimentos asfálticos — criterios de cuantificación

## Qué se mide
- **Carpeta asfáltica = superficie de rodamiento con mezcla asfáltica**, en planta (proyección horizontal), en m².
- Se incluye: carriles de circulación, carriles de estacionamiento pavimentados con asfalto, áreas de intersección (contadas **una sola vez**), ensanches, bahías y gazas asfaltadas.
- Se excluye: camellones, isletas, banquetas, guarniciones, áreas verdes, losas de **concreto hidráulico**, adoquín, terracería, cruces peatonales elevados de concreto.

## Reglas
1. Área = polígono de rodamiento − polígonos excluidos. Nunca `largo × ancho` global si el ancho varía: segmentar por tramos homogéneos o usar polígonos reales.
2. Intersecciones: unir geometrías (`unary_union`) antes de medir para no duplicar.
3. Curvas: medir sobre el eje con su ancho (buffer) o con el polígono real; no aproximar con cuerdas largas.
4. Pendiente: el área en planta es la base; si se requiere área real, factor `1/cos(θ)` documentado por tramo.
5. Cada cifra debe tener **fuente trazable** (geometría OSM, ortofoto, levantamiento) y fecha. Sin dato → marcar "sin medición", **nunca inventar** ni estimar porcentajes de precisión sin validación de campo.

## Referencias normativas (verificar vigencia antes de citar)
- SCT/IMT Normativa: N·CTR·CAR·1·04·006 (carpetas asfálticas con mezcla en caliente).
- Reglamentos municipales de Hermosillo para secciones viales.

## Salida esperada por vialidad
Tramo, longitud eje (m), ancho medio/mín/máx (m), carriles, área bruta, exclusiones, área neta asfáltica, fuente, fecha, banderas de incertidumbre.
