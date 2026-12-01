---
name: gis-geoespacial
description: Manejo de datos geoespaciales (CRS, reproyección, vector/ráster, GeoPackage, GeoJSON) con GeoPandas/Shapely/pyproj/GDAL. Usar al leer, transformar, unir o exportar capas geográficas.
---

# GIS — reglas operativas

- **CRS de trabajo para Hermosillo: UTM 12N (EPSG:32612)**. Datos INEGI suelen venir en EPSG:6372 (ITRF2008 LCC México) o EPSG:4326/6365. Reproyectar explícitamente; nunca medir en grados.
- Formatos: GeoPackage (`.gpkg`) para intermedios; GeoJSON solo para web/intercambio pequeño; Parquet/GeoParquet para volúmenes grandes.
- Verificar siempre: `gdf.crs`, geometrías válidas (`shapely.make_valid`), vacíos, tipos mixtos.
- Operaciones espaciales con índice (`gdf.sindex`, `sjoin`) — evitar bucles O(n²).
- Recortar al área de estudio (bbox/polígono del municipio) **antes** de procesar.
- Guardar intermedios en `data/interim/` (ignorado por git) con nombre que incluya fuente y fecha.
- No imprimir GeoDataFrames completos: usar `len`, `.head(3)`, `.total_bounds`, conteos por tipo.

## Stack sugerido (añadir solo cuando se use)
`geopandas`, `shapely>=2`, `pyproj`, `rasterio`, `pyogrio`. Evitar ArcPy/servicios de pago.
