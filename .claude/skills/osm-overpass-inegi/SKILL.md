---
name: osm-overpass-inegi
description: Consulta de vialidades en OpenStreetMap (Overpass API, Nominatim) e INEGI (Red Nacional de Caminos, Marco Geoestadístico, entorno urbano). Usar al buscar una calle por nombre, descargar geometrías/atributos viales o cruzar fuentes.
---

# OSM / Overpass / INEGI

## Reglas de uso
- **Toda consulta externa pasa por caché**: `scripts/cached_fetch.sh <url> [archivo-post]` (guarda en `.cache/http/`). Repetir consulta = leer caché.
- Respetar políticas: Nominatim ≤1 req/s con User-Agent genérico de la app; Overpass con `[timeout:..]` y área acotada. No descargar planeta/estado completo si basta el municipio.
- Hosts permitidos en el entorno: `overpass-api.de`, `nominatim.openstreetmap.org`, `www.inegi.org.mx`.

## Overpass (plantilla)
```
[out:json][timeout:60];
area["name"="Hermosillo"]["boundary"="administrative"]->.a;   // verificar admin_level del municipio
way["highway"]["name"~"^Bulevar Kino$",i](area.a);
out tags geom;
```
Etiquetas útiles: `highway`, `name`, `alt_name`, `lanes`, `width`, `surface` (asphalt/concrete/paving_stones), `oneway`, `junction`, `area:highway`, `footway=sidewalk`, `sidewalk`, `dual_carriageway` (vías con camellón suelen ser dos `way` paralelos).

## Normalización de nombres
Minúsculas, sin acentos, expandir abreviaturas (Blvd./Bulevar, Av./Avenida, C./Calle), fuzzy match (`rapidfuzz`) con umbral documentado; si hay ambigüedad, devolver candidatos, no adivinar.

## INEGI
- Red Nacional de Caminos (RNC) y Marco Geoestadístico (descargas shapefile por estado: Sonora = 26, Hermosillo = 030).
- Características del entorno urbano (frentes de manzana: recubrimiento de la calle, banqueta, camellón) — útil para validar tipo de superficie.
- Verificar fecha, CRS y licencia de cada producto antes de usar.

## Limitaciones conocidas
`width` y `surface` en OSM suelen faltar o estar desactualizados: tratarlos como dato a validar, nunca como verdad.
