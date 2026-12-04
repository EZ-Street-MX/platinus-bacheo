# Imágenes recientes de Hermosillo: catálogos abiertos y STAC (2026-12-02)

Consultas reales desde el entorno cloud (bbox 28.95–29.20 N, −111.10 a −110.85 E). Objetivo: ≤ 1 m, 2020+, libre y automatizable.
**Resultado: ningún catálogo abierto ofrece imagen ≤ 1 m reciente de la ciudad descargable libremente.** Libre: solo una escena OAM de 0.3 km². Existe archivo VHR 2020–2023 en NASA CSDA, con acceso condicionado.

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
| NASA CSDA (STAC `cmr.earthdata.nasa.gov/stac/CSDA`) | **Hallazgo nuevo.** Búsqueda real en bbox: 951 escenas Maxar/GeoEye. WV03 Pan: 171 escenas 2015–2023 (2020: 26, 2021: 12, 2022: 9, 2023: 15), nubosidad ≈0; WV02 hasta 2023; WV01 hasta 2024; GE01 hasta 2023. Ej.: WV03 2023-07-03 (bbox −111.04/−110.90, 29.00/29.15, cubre el centro) y 2022-04-05 | 2020–2023 · pan 0.31 m (WV03), 0.46 m (WV02/GE01) | Escenas ~14×15 km; varias cubren el centro y la mancha | Datos 'protected': requieren login Earthdata y aprobación CSDA (programa para investigadores con fondos NASA); uso personal no comercial **no verificado/probablemente no elegible** (no pude leer los términos: host bloqueado). Preview 'thumb.jpg' en bucket público | STAC/CMR automatizable (hecho); descarga L1B solo con token y aprobación; `PSScene3Band` 0 escenas |
| Planetary Computer (STAC real) | 1.73 MB de colecciones; ninguna VHR óptica fuera de EE. UU. (NAIP 0 resultados; 3DEP lidar EE. UU.; io-lulc/WorldCover 10 m; HLS 30 m) | – | – | – | Sin utilidad para calzadas |
| Copernicus Data Space (`stac.dataspace.copernicus.eu`) | Colecciones `ccm-optical`, `ccm-sar`, `ccm-hyperspectral-ref-vhr`: 0 ítems en bbox. CCM exige elegibilidad por proyecto (no libre) | – | 0 | restringida | – |
| JOSM imagery index (1,661 capas) | Sin capas nuevas con huella sobre Hermosillo (solo mapa topográfico regional); resto = Bing/Esri/Mapbox/EOX | – | – | – | – |
| Mapillary | cubierto por otro agente | | | | |

## Muestra descargada y comparación
- `data/recientes/oam/oam_5e223b4e_crop200m.tif` (+`.json`, fuera de git): recorte 200×200 m, 2679 px, EPSG:3857, RGB, CC BY 4.0, autor akiwik,i / tirogue.
- Comparación con INEGI 2010 (1 m, tile local `data/ortofotos/6a072b4a…tif`) en la misma ventana:
  `/tmp/claude-0/-home-user-platinus-bacheo/623e23a4-659c-5652-ba61-5f78c6c2f129/scratchpad/cmp.png` (OAM izquierda, INEGI derecha).
  A 7.5 cm se distinguen vehículos, bordes de calzada y sombras; INEGI 2010 es borroso en los mismos puntos (≈ 1 m real), y hay obra nueva
  desde 2010. Georreferencia coincide a escala visual. Limitación: la escena es ladera residencial, **no** Bulevar Solidaridad/Periférico, y
  cubre solo un par de calles: sirve como fixture de validación y etiquetado (calzada vs. concreto vs. banqueta), no como cobertura.

## Hosts a permitir (aún bloqueados)
| Host | Motivo |
|---|---|
| `data.csdap.earthdata.nasa.gov` | Previews/descarga de escenas CSDA (403 del proxy); necesario para ver thumbnails WV03 y probar acceso con login |
| `csdap.earthdata.nasa.gov`, `www.earthdata.nasa.gov`, `urs.earthdata.nasa.gov` | Términos de elegibilidad CSDA y autenticación (token Earthdata gratuito) |
| `api.hotosm.org` | Sin respuesta; innecesario (STAC y API OAM funcionan) |
| `graph.mapillary.com`, `tiles.mapillary.com` | otro agente |
Ya funcionales tras permitir: Planetary Computer, CDSE, CMR, JOSM.

## CSDA: términos de acceso leídos (2026-12-02)
- Quién: «Anyone with an Earthdata Login may sign up: Public clearance is granted immediately»; USG exige ser empleado/contratista/«funded researcher» del gobierno de EE. UU.; USG+ «approved foreign partners acting for the benefit of the US Government» (`csda.earthdata.nasa.gov/access`).
- Aprobación: Public = inmediata, sin revisión; los demás niveles = revisión manual. Sin cuenta se puede explorar, no descargar; enlaces firmados que caducan, con curl/aria2c (`/docs`). Cada ítem «follows the licence tier under which NASA acquired it»; el nivel por ítem solo se ve en Explore con login (no se crean cuentas).
- Licencia Maxar: el enlace de licencia de la colección WV03 es el **NGA NextView EULA** (`csda-maxar-pdfs.s3.amazonaws.com/NGA_NextView_Licensing.pdf`): «The imagery may be used by the U.S. Government» y esta puede darla a gobiernos estatales/locales/extranjeros y ONG. Un particular en México no figura. Permite «any derived product», pero «the product retains the … data license of the source image»; productos sin píxeles (líneas, mapas temáticos) sí son compartibles.
- Inferencia (no verificada): las escenas Maxar quedan en nivel USG, no Public; un usuario sin vínculo con el gobierno de EE. UU. no podría descargarlas. Tampoco hay cláusula de «uso personal no comercial en México».
- Preview sin login: el `thumb.jpg` redirige (307) a `d2lfv8e06v0q6t.cloudfront.net` (bloqueado por el proxy; permitirlo para probar); el S3 público directo da 403. No se descargó.
- Veredicto: **no viable** con las condiciones del usuario (sin solicitudes ni vínculos). Solo sería viable si un tercero con clearance USG/ONG (p. ej. una ONG o dependencia con acceso) entregara las escenas: es una solicitud externa, excluida.

## Recomendación
0. **CSDA existe pero la licencia NextView lo excluye (ver sección arriba); era la única vía a 0.3–0.5 m: NASA CSDA (WV03/WV02/GE01 2020–2023, ≈0 % nubes, cubre la ciudad).** Siguiente paso: permitir
   `data.csdap.earthdata.nasa.gov` y `urs.earthdata.nasa.gov`, leer términos CSDA y probar con token Earthdata gratuito si el uso personal no
   comercial es elegible; si exige solicitud/aprobación institucional, queda fuera de las condiciones (sin solicitudes). Aun así, L1B es imagen
   cruda (RPC, sin ortorrectificar): requeriría ortorrectificar con Copernicus DEM 30 m (error posicional de decenas de m en off-nadir).
1. Fuera de CSDA no existe fuente abierta, automatizable y reciente para toda Hermosillo; no invertir más aquí salvo repetir mensualmente
   OAM (`api.openaerialmap.org/meta?bbox=-111.10,28.95,-110.85,29.20`) y Maxar `events/catalog.json` por nuevos eventos.
2. Usar la escena OAM 2020 (7.5 cm) como verdad visual para validar el segmentador de 1 m (INEGI 2010) en su huella.
3. Para cobertura real habría que pasar a vías ya señaladas (IMPLAN/Catastro, INEGI) o aceptar INEGI 2010 + incertidumbre explícita; Sentinel-2
   (10 m) no resuelve anchos de calzada.
4. Pedir permiso de red para Mapillary solo si se decide ensayar fotogrametría de calle (baja prioridad).

## WV03 Hermosillo 2020+: inventario y búsqueda de copias libres (2026-12-02)
- Consulta reproducida (CMR `granules.umm_json` CSDA, `short_name=WV03_Pan_L1B`/`WV03_MSI_L1B`, bbox lon −111.10..−110.85, lat 28.95..29.20, desde 2020; STAC `cmr.earthdata.nasa.gov/stac/CSDA` da lo mismo): **62 Pan + 62 MS, 0 en L2A**. Inventario: `docs/evaluacion/wv3_hermosillo.csv` (catalog_id, hora UTC, GSD pan/MS, nubes, off-nadir, huella, % vías prioritarias, URLs). Cada fila es una tira/escena (varias por `catalog_id`).
- Metadatos: nubosidad 0 % en las 62; GSD pan medio 0.31–0.39 m según off-nadir (6.7°–28°); huellas ~215–260 km². Hora ≈18:12–18:32 UTC (sol alto, sombras cortas). % urbano de la huella es aproximado (rejilla 500 m de vías OSM, sobreestima); % de las 51 vías sí es geométrico (vías del índice local).
- Mejores (cielo claro, off-nadir bajo, cubren el centro): 2023-07-03 `1040010086530400` (12.8°, 79 % de vías), 2021-04-02 `1040010067A3CA00` (7.1°, 80 %), 2023-07-03 `1040010088630300` (6.7°, pero solo ~0.3 % de vías, es borde).
- **Licencia declarada (CMR colección):** «These data are restricted to NASA Funded Investigators as defined by an End User License Agreement … noncommercial science and research applications only» (AccessConstraints Value=1; licencia: `csda-maxar-pdfs.s3.amazonaws.com/NGA_NextView_Licensing.pdf`). Granule: «provides access … to non-DOD government agencies under terms of its NextView contract. For NASA funded researchers all data requests must be approved by CSDA data managers». Más estricto que lo anotado antes (Public clearance no aplica a Maxar).
- **Copias libres de la misma escena (por catalog_id/fecha): ninguna.** Maxar Open Data: 54 colecciones leídas, 0 con bbox sobre Hermosillo. Element84 (9 col.), Planetary Computer (138), CDSE (`ccm-*-vhr`, exige elegibilidad): sin Maxar/WV. Maxar Discover/Xpress (`discover.maxar.com` → `xpress.maxar.com`; `api.maxar.com` 401 «No JWT bearer token») exige cuenta. AWS Registry, Google/EarthEngine, USGS: host bloqueado, y sin copias conocidas (Maxar Open Data es el único WV público y no cubre Sonora).
- **Descarga de prueba (única pública):** thumbnails `-thumb.jpg` vía cloudfront, sin login, de 2023-07-03 y 2021-04-02 → `data/recientes/wv3/` (+`README.json`). Son 735×870 px para ~15 km ⇒ **≈20 m/px efectivos: inútiles para medir calzadas.** El NTF/BROWSE/XML en `csdap-cumulus-prod-protected` responde 307 a `auth.csdap.earthdatacloud.nasa.gov` (login OAuth); no se siguió ni se forzó.
- **Conclusión: no existe vía legal y sin autenticación a píxeles ≤0.5 m de esas escenas.** Con login tampoco es seguro: la colección está restringida a «NASA Funded Investigators» (uso no comercial de ciencia/investigación) vía aprobación de CSDA (`csdap.earthdata.nasa.gov/signup/maxar/data-request-form/`). Un alumno de preparatoria en México tendría que: (1) crear cuenta Earthdata y registrarse en CSDA; (2) solicitar acceso Maxar y ser aprobado como investigador con fondos NASA o vía un patrocinador elegible, lo que contradice «sin solicitudes a dependencias». Además L1B (NTF ~1 GB/escena, RPC, sin ortorrectificar) requeriría ortorrectificación con DEM.
- Hosts bloqueados (exactos): `registry.opendata.aws`, `catalog.maxar.com`, `resources.maxar.com`, `www.usgs.gov`, `earthexplorer.usgs.gov`, `hydro.nationalmap.gov`, `developers.google.com`; `csdap.earthdata.nasa.gov/access` (403 proxy). Ya permitidos y usados: `cmr.earthdata.nasa.gov`, `data.csdap.earthdata.nasa.gov`, `d2lfv8e06v0q6t.cloudfront.net`, `csda-maxar-pdfs.s3.amazonaws.com`, `maxar-opendata.s3.amazonaws.com`, `csda.earthdata.nasa.gov`, `discover.maxar.com`.

## CSDA con cuenta Earthdata del usuario (2026-12-02)
Token Earthdata no da acceso: `data.csdap…/protected` redirige a login Cognito propio de CSDA. CMR (`AccessConstraints`) de las 23
colecciones CSDA sobre Hermosillo (Maxar WV01–04/GE01/QB02/IKONOS y PlanetScope): «restricted to NASA Funded Investigators … EULA».
Cuenta estudiantil no elegible; no se intentó eludir el login.
