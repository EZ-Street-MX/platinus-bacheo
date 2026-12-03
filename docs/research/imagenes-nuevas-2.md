# Imágenes nuevas (ronda 2): fuentes ≤ 1 m, 2020+, gratuitas y automatizables para Hermosillo

Fecha: 2026-12-03 · bbox -111.10,28.95,-110.85,29.20 · Complementa `recientes-catalogos.md`, `recientes-mexico.md` e
`imagenes-hermosillo-completo.md`; no repite lo ya descartado allí.

## Resultado
**No se encontró ninguna fuente nueva que cumpla todo** (≤ 1 m, 2020+, gratuita, descarga automática, licencia válida
para preparatoria). No se guardó ninguna tesela de prueba: ninguna fuente quedó verificada como libre y con cobertura.
Muchos hosts **no se pudieron consultar** desde este entorno (bloqueados por la red, lista al final). En esos casos
la conclusión viene solo de buscadores web y queda **NO VERIFICADA**.

## Verificado con peticiones reales
| Fuente | Evidencia | Conclusión |
|---|---|---|
| Copernicus Contributing Missions (CDSE STAC `ccm-optical`: Pléiades, SPOT y otras) | `POST stac.dataspace.copernicus.eu/v1/search` con el bbox y fechas 2020–2026: **0 resultados** (HTTP 200). La extensión de la colección es lon −83.7 a 65.8, así que no llega a −111. Licencia `other`; acceso CCM solo para usuarios de servicios Copernicus | Sin cobertura. Descartada |
| OSM editor-layer-index (`imagery.geojson`, 6.5 MB, HTTP 200) | Se cruzaron las huellas de todas las entradas con el bbox (Shapely). La única entrada local es `inegi-wms`. Las globales son Bing, Esri y Mapbox (prohibidas), EOX S2 cloudless 2017–2025 (10 m) y el mosaico OAM de Kontur | Nada nuevo (confirma `recientes-mexico.md`) |
| OpenAerialMap API | `meta?bbox=…`: `found=1` (la misma escena de 2020, 7.5 cm, 0.3 km²) | Sin cambios |
| ArcGIS Online (búsqueda REST pública) | Búsquedas por texto "Hermosillo/Sonora + ortofoto/imagery": 0 o 1 resultados (sin imagen). Búsqueda por bbox de Image/Map Service, WMS y WMTS, hasta 1000 resultados por tipo: **0 servicios locales** (solo globales) | Ni el municipio ni el estado publican imagen en AGOL |
| datos.gob.mx (CKAN API, con User-Agent) | `ortofoto`: 0, `ortomosaico`: 0, `Hermosillo`: 0, `imagen satelital`: 1 (SEMAR, ajena) | Nada |
| figshare API | "Hermosillo", "Sonora orthomosaic", "Sonora UAV": sin datasets de imagen | Nada |
| Hugging Face API | "hermosillo": solo llamadas 911; "sonora": textos; "mexico aerial/satellite/orthophoto": 0 | Nada |
| Repositorio UNISON (`repositorioinstitucional.uson.mx`, HTTP 200) | Sitio DSpace-CRIS; `/discover` da 404 y la API REST no devolvió JSON | No se pudo buscar dentro. Lo conocido (Epistemus 2023) cubre solo el campus |

## Solo por buscador web (NO verificado con petición directa)
| Fuente | Hallazgo | ¿Sirve? |
|---|---|---|
| IDESON / Gobierno de Sonora | `ideson.sonora.gob.mx`, `siget`, `catastro.sonora` e `ice.sonora` no resuelven desde aquí. Las búsquedas web no devuelven ningún geoportal, WMS ni ortofoto estatal. Lo único estatal-académico es el visor de pobreza de COLSON (`colson.edu.mx:8099/dpsonVisor`, 279 capas temáticas, sin ortofoto según el artículo de INVURNUS) | No hallado |
| IMPLAN y Catastro Hermosillo | Ya documentado: sin WMS público. `mapas.` y `catastro.hermosillo.gob.mx` siguen bloqueados | Sin cambios |
| UNISON, CIAD, CESUES (Zenodo, OSF, Dryad) | Zenodo da 403 (protección anti-bot); OSF y Dryad no resuelven. La búsqueda web solo halla datasets de dron en **Guaymas** (estero El Soldado, 2019, 314 fotos) y **Álamos** (bosque seco, DiB 2023). Nada en Hermosillo | No |
| ESA Third Party Missions (Pléiades, SPOT, Pléiades Neo, Kompsat) | Las muestras gratuitas son escenas fijas: Pléiades Neo en Marseille y Nigeria; Kompsat-1 en "50 European Cities"; SkySat, WV3, GEOSAT-2 y Vision-1 sin México listado. Licencia de muestras Airbus: *"for technical evaluation purpose only"*. El archivo Pléiades y SPOT vía ESA es para Estados ESA/cooperantes y China, con propuesta de proyecto | No (sin Hermosillo; no elegible) |
| Planet Education & Research | *"accredited universities… a university email address is required"*; además PlanetScope es de 3 m | No elegible (preparatoria) |
| Airbus OneAtlas, prueba de 30 días | Cuenta comercial; licencia de evaluación | No apta |
| UP42 y SkyWatch (créditos educativos) | Hosts bloqueados; la búsqueda no halló ningún programa educativo | NO VERIFICADO; improbable |
| Jilin-1 "Global Map" (0.5 m, Chang Guang) | Existe como producto (2024). No se hallaron términos de uso ni una API gratuita documentada | NO VERIFICADO; licencia desconocida, no usar |
| Copernicus EMS | Activaciones en México: EMSR571 (incendios 2022), EMSR717 (incendios 2024), EMSR774 (Veracruz 2024). Ninguna en Sonora según la búsqueda; AOI de EMSR717 no revisados (host bloqueado) | No |
| International Charter | Activaciones 847 (2023) y 918 (huracán John 2024), fuera de Sonora. Sin activación en Hermosillo | No |
| HOT Tasking Manager | Sin proyectos en Hermosillo/Sonora; las campañas en México usan Esri (prohibido para nosotros) | No |
| SeeFar (AWS) | Sus partes son Satellogic (ya descartada) y WorldStrat/Airbus (CC BY-NC, 1.5 m, sitios fijos); sin cobertura de Hermosillo indicada | No |

## Hosts bloqueados en este entorno (habría que permitirlos en `platinus-bacheo` para verificar)
`earth.esa.int`, `dragon3.esa.int`, `tpm-ds.eo.esa.int`, `mapping.emergency.copernicus.eu`, `disasterscharter.org`,
`ideson.sonora.gob.mx`, `catastro.sonora.gob.mx`, `mapas.hermosillo.gob.mx`, `catastro.hermosillo.gob.mx`,
`api.osf.io`, `datadryad.org`, `zenodo.org` (403), `tasks.hotosm.org`, `api.up42.com`, `wiki.openstreetmap.org`,
`registry.opendata.aws`, `codeload.github.com`.

## Recomendación
1. Dar por agotada la vía de imagen ≤ 1 m reciente, gratuita y automática para Hermosillo. Ninguna de las 6 categorías
   da una fuente utilizable.
2. Si se quiere cerrar la duda: pedir a Claude local (`agente:claude-local`) que abra desde la computadora del usuario
   `ideson.sonora.gob.mx` y `mapas.hermosillo.gob.mx` y busque un GetCapabilities. Es la única pista con algo de
   probabilidad, y aun así no verificada.
3. Seguir con INEGI 2010 + Sentinel-2 y declarar la incertidumbre explícitamente (regla 2 de AGENTS.md).
