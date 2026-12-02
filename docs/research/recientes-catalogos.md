# Imágenes recientes de Hermosillo: catálogos abiertos y STAC (2026-12-02)

Consultas reales desde el entorno cloud (bbox 28.95–29.20 N, −111.10 a −110.85 E). Objetivo: ≤ 1 m, 2020+, libre y automatizable.
**Resultado: ningún catálogo abierto accesible ofrece imagen óptica ≥ 1 m reciente de la ciudad.** La única VHR reciente es una escena OAM de 0.3 km².

| Fuente | Consulta / resultado | Fecha · GSD | Cobertura vs bbox | Licencia / procesamiento | Descarga |
|---|---|---|---|---|---|
| OpenAerialMap (`api.openaerialmap.org/meta`, STAC `api.imagery.hotosm.org`) | found=1 (única imagen; resto del STAC = DEM Copernicus 30 m) | 2020-01-17 · 0.0746 m | ~0.61×0.69 km (≈0.3 km², cerro/colonia ≈29.038 N, −110.953 E); 0.005 % de la mancha | CC BY 4.0, uso automatizado OK | HTTPS/S3 anónimo, COG por `/vsicurl/` (hecho) |
| Maxar Open Data (`s3://maxar-opendata/events/catalog.json`) | 56 eventos listados; ninguno en México/Sonora (incl. 2025: Melissa, Texas, LA) | – | 0 | CC BY-NC 4.0 (compatible) | S3 anónimo, pero sin datos locales |
| Element84 earth-search | 9 colecciones; `naip` (solo EE. UU.) → 0 resultados; Sentinel-2 C1 con escenas hasta 2026-11-29 | S2: 10 m | total | libre | STAC; sin VHR para México |
| Umbra Open Data (STAC estático, rastreo completo) | 1,558 ítems, 0 intersectan bbox | – | 0 | CC BY 4.0 | S3 anónimo |
| Capella Open Data (STAC `by-datetime`, rastreo completo) | 9,631 ítems, 0 intersectan bbox | – | 0 | CC BY 4.0 | S3 anónimo |
| Satellogic EarthView | ver `poc-earthview-inegi.md` (sin cobertura, ≈160 km al sur) | 1 m | 0 | CC BY 4.0 | S3 |
| Índice de capas OSM (editor-layer-index, espejo de JOSM) | Capas con huella sobre Hermosillo: solo INEGI WMS (6–7 m efectivos). Globales: Bing/Esri/Mapbox (prohibidas), EOX Sentinel-2 cloudless 2017–2025 (10 m) | 2017–2025 · 10 m | total | EOX: CC BY-NC (OSM-permitido) | WMS; sin ganancia sobre Sentinel-2 |
| GitHub: awesome-satellite-imagery-datasets (chrieke, RS-GISer y forks) | Listas de datasets anotados (SpaceNet, xView, etc.); ninguno de México/Hermosillo | – | 0 | – | – |
| Planetary Computer, Copernicus Data Space (VHR Contributing Missions), NASA CSDA/CMR, Mapillary, JOSM, Planet | **Bloqueados por el proxy** (ver abajo). PC: sus únicas colecciones ≤ 1 m (NAIP) son EE. UU.; CDSE VHR y CSDA exigen elegibilidad/solicitud (no automático) | – | – | – | – |

## Muestra descargada y comparación
- `data/recientes/oam/oam_5e223b4e_crop200m.tif` (+`.json`, fuera de git): recorte 200×200 m, 2679 px, EPSG:3857, RGB, CC BY 4.0, autor akiwik,i / tirogue.
- Comparación con INEGI 2010 (1 m, tile local `data/ortofotos/6a072b4a…tif`) en la misma ventana:
  `/tmp/claude-0/-home-user-platinus-bacheo/623e23a4-659c-5652-ba61-5f78c6c2f129/scratchpad/cmp.png` (OAM izquierda, INEGI derecha).
  A 7.5 cm se distinguen vehículos, bordes de calzada y sombras; INEGI 2010 es borroso en los mismos puntos (≈ 1 m real), y hay obra nueva
  desde 2010. Georreferencia coincide a escala visual. Limitación: la escena es ladera residencial, **no** Bulevar Solidaridad/Periférico, y
  cubre solo un par de calles: sirve como fixture de validación y etiquetado (calzada vs. concreto vs. banqueta), no como cobertura.

## Hosts a permitir (bloqueados por el proxy; no descartados)
| Host | Motivo |
|---|---|
| `planetarycomputer.microsoft.com`, `*.blob.core.windows.net` | STAC/datos PC; confirmar si hay algo útil (se espera solo NAIP/EE. UU.) |
| `stac.dataspace.copernicus.eu`, `catalogue.dataspace.copernicus.eu` | VHR Contributing Missions (probable acceso restringido por elegibilidad) |
| `cmr.earthdata.nasa.gov`, `csdap.earthdata.nasa.gov` | NASA CSDA (Maxar/Planet; requiere cuenta/aprobación) |
| `graph.mapillary.com`, `tiles.mapillary.com` | Cobertura de fotos de calle (alternativa no aérea, CC BY-SA) |
| `josm.openstreetmap.de` | Índice JOSM oficial (el espejo GitHub ya se usó; innecesario) |
| `api.hotosm.org` | Otras APIs OAM (la STAC y la API antigua ya responden) |

## Recomendación
1. No existe fuente abierta, automatizable y reciente para toda Hermosillo en estos catálogos; no invertir más aquí salvo repetir mensualmente
   OAM (`api.openaerialmap.org/meta?bbox=-111.10,28.95,-110.85,29.20`) y Maxar `events/catalog.json` por nuevos eventos.
2. Usar la escena OAM 2020 (7.5 cm) como verdad visual para validar el segmentador de 1 m (INEGI 2010) en su huella.
3. Para cobertura real habría que pasar a vías ya señaladas (IMPLAN/Catastro, INEGI) o aceptar INEGI 2010 + incertidumbre explícita; Sentinel-2
   (10 m) no resuelve anchos de calzada.
4. Pedir permiso de red para Mapillary solo si se decide ensayar fotogrametría de calle (baja prioridad).
