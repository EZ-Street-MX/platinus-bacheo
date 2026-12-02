# Imágenes recientes de Hermosillo: fuentes mexicanas, estatales, municipales y académicas (2026-12-02, Claude)

**Veredicto (2.ª ronda, hosts ya permitidos): sigue sin existir imagen ≥2020 y ≤1 m, urbana, pública y descargable en fuentes mexicanas.
Hallazgo clave: el Catastro Municipal de Hermosillo SÍ tiene vuelo fotogramétrico + ortofotos (110 km², SEDATU PEMC 2022), pero no están publicados (visores municipales usan Google Maps = prohibido).**

## Alcance de red (peticiones reales, 2026-12-02)
- Ahora alcanzables: datos.gob.mx (CKAN, **requiere User-Agent de navegador**; sin UA da 403 Akamai), arcgis.com REST, sistemas.sedatu.gob.mx, implanhermosillo.gob.mx, hermosillo.gob.mx, idegeo.centrogeo.org.mx, gaiamapas.inegi.org.mx, www.gob.mx.
- Siguen bloqueados: `www.sonora.gob.mx` y `sidur.sonora.gob.mx` (403 aun con UA), `icreson.sonora.gob.mx` (redirección de icreson.gob.mx), `www.conabio.gob.mx`, `geoportal.conabio.gob.mx`, `repositorioinstitucional.uson.mx`, `catastro.hermosillo.gob.mx`, `mapas.hermosillo.gob.mx` (sin DNS/bloqueo).

## Resultados de la 2.ª ronda
- **datos.gob.mx CKAN** (8 consultas: ortofoto, ortomosaico, imagen aérea/satelital, WMS, vuelo fotogramétrico, Sonora/Hermosillo): 0 conjuntos de imagen; solo 1 irrelevante (movimiento aeroportuario).
- **ArcGIS Online** (11 consultas × Image/Map/WMS/WMTS/Feature/Web Map): 0 ImageServer/ortofoto de Sonora/Hermosillo. La cuenta municipal `HERMOSILLO` (10 ítems públicos) solo tiene web maps 2016-17 con capas vectoriales de obra de pavimentación (base OSM): útil como vialidad/obra, no imagen.
- **SEDATU PEMC Hermosillo 2022** (`…/proyectos/2022/Hermosillo, Son. PEMC 2022.pdf`): «Cobertura de la cartografía en km²: vuelo fotogramétrico 110.00; ortofotos 110.00; restitución 110.00»; vuelos en 35,000 predios, meta 125,000 en 2022. PEMC 2023: indica «capas y ortofotos de vuelos» en un Componente GIS interno. Sin GSD ni fecha; no publicado.
- **IMPLAN** (sitio WordPress 2025: biblioteca, estudios, proyectos, planeación, sevac): sin visor, WMS ni descargas de imagen. `hermosillo.gob.mx/mapainteractivo` usa Google Maps API (prohibido).
- **CentroGeo IDEGeo**: API v2 responde, 0 capas Hermosillo/Sonora/imagen. **INEGI gaiamapas** WMS/WMTS: solo `MapaBaseOrtofotos` (ya descartado, 6–10 m).
- Sin GetCapabilities nuevo que probar ni muestra nueva pública: no se descargó más.

## Candidatos
| # | Fuente | Fecha captura | GSD | Cobertura | Licencia | Descarga automatizable | Estado |
|---|---|---|---|---|---|---|---|
| 1 | OpenAerialMap «akiwik,i» (tirogue, dron) | 2020-01-17 | 0.075 m | ~0.3 km² (0.6×0.5 km), colonia en −110.953, 29.038 | CC BY 4.0 | Sí: `api.openaerialmap.org/meta?bbox=…` + GeoTIFF en S3 | **DESCARGADO** (único registro OAM en el bbox 28.95–29.20 / −111.10…−110.85). Sirve de fixture, no cubre vialidades |
| 2 | Catastro Municipal Hermosillo (vuelo+ortofotos, SEDATU PEMC 2022) | ≈2021-22 (no declarada) | n/d | 110 km² | n/d | NO publicado: solo cifra en PDF; imagen en Componente GIS interno | **EXISTE pero sin acceso público**; única vía = solicitud (excluida) |
| 3 | IMPLAN Hermosillo («Instituto Municipal de Planeación, Movilidad y Espacio Público») / Catastro Municipal | n/d | n/d | Municipio | n/d | Sin visor/WMS público hallado (3 búsquedas); `implanhermosillo.gob.mx`, `hermosillo.gob.mx`, `mapas.hermosillo.gob.mx` bloqueados | SIN visor/descarga (verificado 2026-12-02 en el sitio). May-2026: herramienta de calor con WRI (El Imparcial), sin evidencia de que publique imagen |
| 4 | ICRESON / Catastro Sonora | n/d | n/d | Estado | n/d | Sin visor hallado | NO VERIFICADO: `icreson.sonora.gob.mx` bloqueado |
| 5 | IDE/SIG Gobierno de Sonora, SIDUR, Protección Civil | n/d | n/d | n/d | n/d | Búsqueda no halló ninguna IDE ni WMS estatal de Sonora | Probablemente no existe público; sin prueba directa |
| 6 | datos.gob.mx (CKAN) | n/d | n/d | n/d | Libre Uso MX | CKAN consultado (UA navegador) | 0 imágenes |
| 7 | CONABIO, CONAGUA, SEDATU geoportales | n/d | n/d | n/d | n/d | Hosts bloqueados (CONABIO) | NO VERIFICADO (esperable: coberturas Sentinel/Landsat/RapidEye 5–30 m, no ≤1 m) |
| 8 | CentroGeo IDEGeo (GeoNode) | n/d | n/d | n/d | n/d | API consultada: 0 capas | Sin imagen |
| 9 | UNISON / CICESE / tesis con ortomosaicos | 2023 (paper campus) | mm-cm | Campus UNISON (Epistemus 2023: modelo digital del campus por dron) | n/d | Solo artículo; sin ortomosaico publicado hallado | Cobertura minúscula; no sirve para ciudad |
| 10 | Licitaciones/obra pública con ortofotos en anexos | n/d | n/d | por obra | n/d | Sin hallazgos por búsqueda web | NO VERIFICADO; requiere CompraNet/Sonora (hosts bloqueados) |

## Muestra descargada (fuera de git)
- `data/recientes/oam-tirogue/oam_5e223b0.tif` (20 MB, 8192×9216, 3 bandas, EPSG:3857, 0.0746 m) + `meta.json` + `METADATO.md`. Atribución: tirogue / OpenAerialMap, CC BY 4.0.
- Comparación visual con INEGI 2010 (1 m, `data/ortofotos/6a072b4a…tif`), misma ventana −110.9564…−110.9502 / 29.0355…29.0403, reducida a 400 px:
  `/tmp/claude-0/-home-user-platinus-bacheo/623e23a4-659c-5652-ba61-5f78c6c2f129/scratchpad/cmp.png`.
  Resultado: a 7.5 cm se distinguen carriles, juntas de pavimento, banquetas, autos y sombras de forma nítida; a 1 m/2010 las calles se ven pero hay bordes
  difusos y la vía principal (avenida diagonal inferior) cambió de uso del suelo alrededor (nuevas construcciones). Cobertura OAM limitada a ~0.3 km²: sin valor de cobertura, solo de validación.
  No es Bulevar Solidaridad ni Periférico (única imagen reciente alcanzable).

## Hosts a permitir (pendientes)
- `www.sonora.gob.mx`, `sidur.sonora.gob.mx` (403 aun con UA; geoportal/SIDUR estatal), `icreson.sonora.gob.mx` (catastro estatal).
- `www.conabio.gob.mx`, `geoportal.conabio.gob.mx`; `repositorioinstitucional.uson.mx` (tesis UNISON); `catastro.hermosillo.gob.mx`, `mapas.hermosillo.gob.mx`.

## Siguiente paso
Fuera de esta categoría (gratuitas y automatizables): STAC/OAM periódico y Maxar/Vantor open data. Dentro: solo la solicitud al Catastro/IMPLAN por el vuelo 2021-22 (110 km², excluida por reglas; dejar documentada para el usuario).
