# INEGI: imágenes de Hermosillo posteriores a 2010 — informe (Claude, consultas 2026-12-02)

**Veredicto: NO existe en INEGI ninguna imagen (ortofoto, foto aérea o satelital) posterior a 2010 de Hermosillo que sea descargable de forma automática y gratuita.**
Lo post-2010 que INEGI tiene (GeoEye 2013, WorldView 2017, Sentinel/Landsat) solo se publica como *índice + miniatura*; el original es por solicitud/compra (no viable por reglas del proyecto).
La ortofoto 1:10 000 color 1 m de 2010 sigue siendo la mejor imagen INEGI libre. Lo único descargable y nuevo es un MDS 2019/2020 (altura, no imagen).

## Tabla de hallazgos
| Producto | Fecha captura | GSD / escala | Cobertura Hermosillo | Licencia | Descarga automatizada gratis |
|---|---|---|---|---|---|
| SIIV (índice de fotografía aérea) | Sonora: 1970–1998 (máx. 1998; catálogo nacional máx. 2006) | 1:10 000 a 1:150 000 | 140 fotos en bbox (1973–1994), B/N | n/a | **No**: solo índice de vuelos, sin imágenes |
| Ortofoto digital 1:10 000 color (actual) | jul/ago-2010 | 1 m | Toda la mancha urbana (41 hojas) | Libre uso INEGI | Sí (ya implementado) |
| Ortofoto 1:10 000 edición 2011 (Sonora) | 2011 | 1 m color | Solo H12D11a1-a4 (no es Hermosillo) | Libre uso | Sí, pero irrelevante |
| Ortofotos 1:10 000 B/N 2004; 1:20 000 1995-2003 | 1995–2004 | 1–2 m B/N | Sí | Libre uso | Sí (más viejas) |
| Inventario Nacional de Imágenes de Satélite: GeoEye-1 pancromática | 08/02/2013 | alta (≈0.5 m, no indicada en ficha) | Cubre Hermosillo (5 escenas: 999990008040, 8043, 8048, 8113, 8120) | Libre uso (términos generales) | **No**: solo miniatura JPG 915x1333 (~15 m/px); .tif/.zip/.ntf devuelven HTML (soft-404). Original por solicitud |
| Ídem WorldView-2 orto 2A fusionada | 15/12/2017 (UPC 999990026619 y otras) | alta | Sí (28.99–29.13 N, −111.0 a −110.88) | Idem | **No** (solo miniatura) |
| Sentinel-2A/B 2018-19, Landsat-8 2015-17 (inventario) | 2015–2019 | 10–30 m | Sí | Idem | Solo miniaturas; resolución inútil de todos modos (mejor bajarlos de Copernicus/USGS) |
| WMS gaia `.../NLB/tunnel/wms/wms61`: capas c815-c826 GeoEye 2009-2021, c830-c842 WorldView 2010-2022, RapidEye, Landsat | 2009–2022 | — | — | — | **No sirven**: son polígonos de cobertura (líneas azules), no imagen (verificado con GetMap) |
| WMS gaia capa `Ortofotos` (cascada) | no indicada | ≈10 m/px en Hermosillo (pixelada a 0.3 m/px de salida) | Sí | Libre uso | Sí pero inútil: más grueso que el ZIP de 1 m |
| MDS 1.5 m (UPC 889463845966 etc., H12D41d3...) | insumos WorldView-2 2017-12-15 + 2019-09-11 (metadato); edición 2020 | 1.5 m, altura (DSM fotogramétrico) | Hojas 1:10 000 (probado d3) | Libre uso (terminos.html) | **Sí**: `.../imagen_cartografica/1_10_000/lidar/1_5m/Superficie/<UPC>_t.zip`, 44 MB, HTTP 200 sin login |
| MDE 5 m "LiDAR" 2011/2012 y MDS/MDT 5 m 2016-17 | 2011–2017 | 5 m | Sí | Libre uso | Sí (altura, no imagen) |
| Cartas topográficas / Información topográfica 1:50 000 (2015, 2023), vectoriales 2019/2021 | 2015–2023 | vector/ráster | Sí | Libre uso | Sí; no son fotografía |

## Endpoints verificados
- SIIV (`https://www.inegi.org.mx/app/geo2/siiv/`, el host `gslb.inegi.org.mx` está bloqueado por el proxy; el mismo path en `www.inegi.org.mx` funciona):
  `POST .../siiv/filtroRegistros.do` (form-urlencoded) con **todos** los campos: `currentPage=1&itemsOnPage=14000&nomEnt=26&vuelo_1=&fecha3=&pelicula=&bote=&coord=&selArea=&rollo=&linea=` (nomEnt = clave de entidad; con nombre devuelve 0; `fecha3=<año>` da HTTP 500). Devuelve JSON con gid, fecha3, escala, pelicula, lat/lon, carta. Sonora = 13 576 fotos; Hermosillo (bbox) 140. Catálogos: `cargaCatalogos.do?tipo=ANIOS` (1953–2006), `PELICULA`, `VUELO`, `ENTIDAD`. WMS de índices: `getMap.do` capa `siiv4:indicesvuelos2022`.
- Catálogo interna_v2 (mismo POST del informe anterior): sin `point`, `enti:"26"`, `busc:"Ortofoto"` → 1 450 productos Sonora; ediciones color 1 m: 2005, 2006, 2007, 2009, 2010 (424), 2011 (4, H12D11). Con `point` en Hermosillo: 132 productos, sin ortoimagen posterior a 2010. La paginación devuelve tamaños irregulares; iterar `pag` hasta vacío. Búsquedas "Ortoimagen"/"fotografía aérea" → 0.
- Ficha: `GET /app/api/productos/interna_v2/ficha/datos?upc=<UPC>&lang=false` (campos satélite, fechatoma, nivel_prod).
- WMS 1.1.1: `https://gaia.inegi.org.mx/NLB/tunnel/wms/wms61?SERVICE=WMS&REQUEST=GetCapabilities` (MapServer 6.4.1, EPSG:4326/900913). Hosts `mapservices/gaiamapas/antares/sigeo.inegi.org.mx` bloqueados por el proxy (403): el WMS cascada `gaiamapas.../mdmCache/service/wms` no se pudo probar.
- Términos: https://www.inegi.org.mx/inegi/terminos.html: libre uso con atribución a INEGI y aviso de transformaciones; no menciona imágenes ni acceso automatizado.

## Fotos aéreas sin ortorrectificar (punto 4)
No hay fotos aéreas INEGI de Hermosillo posteriores a 1994 en el SIIV (nada post-1998 en Sonora), y el SIIV es índice sin descarga: **no hay nada que georreferenciar**. La prueba ORB/SIFT no aplica. (Las imágenes satelitales 2013/2017 sí existirían, pero solo por solicitud.)

## Recomendación
1. Mantener ortofoto INEGI 2010 como única fuente INEGI de imagen (ya implementada); no invertir más en buscar imágenes INEGI recientes (ya descartado con evidencia).
2. Para imágenes recientes usar fuentes ya aprobadas/pendientes (OAM 2020 6.5 cm, drones, etc.), no INEGI.
3. Opcional (bajo costo, no imagen): usar el **MDS 1.5 m (2017-19)** de INEGI, que es descargable automáticamente, para detectar vegetación/edificios/cambios altos frente al 2010; la utilidad para asfalto es marginal (1.5 m, fotogramétrico, sin distinguir pavimento).
Siguiente paso de implementación (si se desea 3): en `platinus/fuente_inegi.py`, mismo catálogo con `busc:"Modelo digital de elevación"` y `point`, filtrar "superficie ... 1.5 metros", bajar `_t.zip` y registrar como capa auxiliar. No se escribió código en `platinus/`.
Muestra descargada: `data/p2010/mds.zip` (fuera de git); notas/scripts de la consulta en `.cache/p2010/`.
