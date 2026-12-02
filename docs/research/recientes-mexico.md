# Imágenes recientes de Hermosillo: fuentes mexicanas, estatales, municipales y académicas (2026-12-02, Claude)

**Veredicto: NO se encontró ninguna imagen aérea/satelital ≥2020 y ≤1 m, de cobertura urbana, descargable sin solicitud, en fuentes mexicanas públicas.
Solo se pudo verificar con peticiones reales lo alcanzable desde este entorno (casi todo `.gob.mx` está bloqueado por el proxy, ver «Hosts a permitir»); lo no probado queda como NO VERIFICADO, no descartado.**

## Alcance de red (peticiones reales, `curl -I`/WebFetch, 2026-12-02)
- Alcanzables: `www.inegi.org.mx`, `gaia.inegi.org.mx` (INEGI ya agotado: `inegi-post2010.md`), `api.openaerialmap.org`, `oin-hotosm-temp.s3.amazonaws.com`.
- Bloqueados (403 CONNECT / ENOTFOUND): todo lo demás de la lista de abajo. La búsqueda web (WebSearch) sí funciona pero solo devuelve PDFs/noticias, no endpoints de servicios.

## Candidatos
| # | Fuente | Fecha captura | GSD | Cobertura | Licencia | Descarga automatizable | Estado |
|---|---|---|---|---|---|---|---|
| 1 | OpenAerialMap «akiwik,i» (tirogue, dron) | 2020-01-17 | 0.075 m | ~0.3 km² (0.6×0.5 km), colonia en −110.953, 29.038 | CC BY 4.0 | Sí: `api.openaerialmap.org/meta?bbox=…` + GeoTIFF en S3 | **DESCARGADO** (único registro OAM en el bbox 28.95–29.20 / −111.10…−110.85). Sirve de fixture, no cubre vialidades |
| 2 | SEDATU Proyecto Ejecutivo Catastral Hermosillo (PEMC 2022 y 2023, GP-SON-PEC-55-2022) | ¿2022-23? | n/d | Hermosillo (probable) | n/d | Solo PDF del proyecto en `sistemas.sedatu.gob.mx`; no se publica la imagen | NO VERIFICADO: host bloqueado; el PDF podría indicar si hubo vuelo/ortofoto y su GSD/fecha. Pista útil para saber quién custodia el mosaico |
| 3 | IMPLAN Hermosillo («Instituto Municipal de Planeación, Movilidad y Espacio Público») / Catastro Municipal | n/d | n/d | Municipio | n/d | Sin visor/WMS público hallado (3 búsquedas); `implanhermosillo.gob.mx`, `hermosillo.gob.mx`, `mapas.hermosillo.gob.mx` bloqueados | NO VERIFICADO. May-2026: herramienta de calor con WRI (El Imparcial), sin evidencia de que publique imagen |
| 4 | ICRESON / Catastro Sonora | n/d | n/d | Estado | n/d | Sin visor público hallado en búsqueda | NO VERIFICADO (hosts `icreson.gob.mx`, `catastro.sonora.gob.mx` bloqueados) |
| 5 | IDE/SIG Gobierno de Sonora, SIDUR, Protección Civil | n/d | n/d | n/d | n/d | Búsqueda no halló ninguna IDE ni WMS estatal de Sonora | Probablemente no existe público; sin prueba directa |
| 6 | datos.gob.mx (CKAN) | n/d | n/d | n/d | Libre Uso MX | API `package_search` bloqueada | NO VERIFICADO; consultar `q=ortofoto|ortomosaico|imagen` con `organization` de Sonora/Hermosillo |
| 7 | CONABIO, CONAGUA, SEDATU geoportales | n/d | n/d | n/d | n/d | Hosts bloqueados | NO VERIFICADO (esperable: coberturas Sentinel/Landsat/RapidEye 5–30 m, no ≤1 m) |
| 8 | CentroGeo IDEGeo (GeoNode) | n/d | n/d | n/d | n/d | `idegeo.centrogeo.org.mx` bloqueado; búsqueda solo mostró capa de Navojoa | NO VERIFICADO; GeoNode tiene API REST pública (`/api/v2/datasets`) |
| 9 | UNISON / CICESE / tesis con ortomosaicos | 2023 (paper campus) | mm-cm | Campus UNISON (Epistemus 2023: modelo digital del campus por dron) | n/d | Solo artículo; sin ortomosaico publicado hallado | Cobertura minúscula; no sirve para ciudad |
| 10 | Licitaciones/obra pública con ortofotos en anexos | n/d | n/d | por obra | n/d | Sin hallazgos por búsqueda web | NO VERIFICADO; requiere CompraNet/Sonora (hosts bloqueados) |

## Muestra descargada (fuera de git)
- `data/recientes/oam-tirogue/oam_5e223b0.tif` (20 MB, 8192×9216, 3 bandas, EPSG:3857, 0.0746 m) + `meta.json` + `METADATO.md`. Atribución: tirogue / OpenAerialMap, CC BY 4.0.
- Comparación visual con INEGI 2010 (1 m, `data/ortofotos/6a072b4a…tif`), misma ventana −110.9564…−110.9502 / 29.0355…29.0403, reducida a 400 px:
  `/tmp/claude-0/-home-user-platinus-bacheo/623e23a4-659c-5652-ba61-5f78c6c2f129/scratchpad/cmp.png`.
  Resultado: a 7.5 cm se distinguen carriles, juntas de pavimento, banquetas, autos y sombras de forma nítida; a 1 m/2010 las calles se ven pero hay bordes
  difusos y la vía principal (avenida diagonal inferior) cambió de uso del suelo alrededor (nuevas construcciones). Cobertura OAM limitada a ~0.3 km²: sin valor de cobertura, solo de validación.
  No es Bulevar Solidaridad ni Periférico (única imagen reciente alcanzable).

## Hosts a permitir (motivo)
- `www.datos.gob.mx`, `datos.gob.mx`: API CKAN, búsqueda de ortofotos/WMS publicados.
- `www.arcgis.com`, `hub.arcgis.com`, `services.arcgis.com`: descubrir Hubs/FeatureServer/ImageServer propios de Sonora/Hermosillo (solo servicios con propietario gobierno MX; NO basemaps Esri).
- `implanhermosillo.gob.mx`, `www.hermosillo.gob.mx`, `mapas.hermosillo.gob.mx`: visor/datos abiertos municipales.
- `www.sonora.gob.mx`, `sidur.sonora.gob.mx`, `icreson.gob.mx`: geoportal estatal y catastro.
- `sistemas.sedatu.gob.mx`: leer PDF del proyecto catastral (¿vuelo, GSD, fecha?).
- `idegeo.centrogeo.org.mx`, `geoportal.conabio.gob.mx`, `www.gob.mx`, `repositorioinstitucional.uson.mx`: catálogos de capas y repositorio académico.
- `openaerialmap.org`, `tiles.openaerialmap.org`, `api.imagery.hotosm.org`: repetir consulta STAC/OAM y visor.

## Siguiente paso
Con los hosts permitidos: (1) CKAN `package_search`; (2) `arcgis.com/sharing/rest/search` con `q=Hermosillo (ortofoto OR ortomosaico OR imagen)` filtrando `owner` gubernamental; (3) leer los PDF SEDATU 2022/2023; (4) GetCapabilities en cualquier WMS/WMTS hallado.
Sin esos hosts, la única vía restante para ≤1 m reciente en esta categoría es la solicitud a IMPLAN, excluida por reglas del proyecto.
