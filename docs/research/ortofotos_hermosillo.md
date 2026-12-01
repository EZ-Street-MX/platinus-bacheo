# Fuentes abiertas de ortofotos/imágenes para Hermosillo (GSD <= ~0.5 m)

Fecha de consulta: 2026-12-01. Autor: claude (investigación). Uso personal/interno no comercial.
Complementa los issues #4 y #11 (INEGI imgar, Mapbox e IMPLAN ya cubiertos allí; no se repite).
Solo se cita lo verificado con WebFetch/WebSearch en esa fecha; lo demás se marca **NO VERIFICADO**.
No se descargó ninguna imagen ni se tocó Google/Bing/Mapbox/Esri.

## Resumen y ranking

| # | Fuente | GSD | Cobertura Hermosillo | Licencia | Descarga automática | Veredicto |
|---|---|---|---|---|---|---|
| 1 | IMPLAN Hermosillo / Ayuntamiento (solicitud) | NO VERIFICADO (se pide <=0.30 m) | probable total | por negociar | no (entrega manual) | Mejor opción a largo plazo: enviar solicitud (abajo) |
| 2 | OpenAerialMap (OIN, AWS) | 0.075 m (1 imagen) | solo ~0.6 x 0.5 km | CC BY 4.0 | sí (HTTPS/S3 anónimo) | Útil como piloto/validación; no cubre la ciudad |
| 3 | Dron propio/comunitario (subido a OAM o privado) | 0.02-0.10 m | por corredor | la que usted elija | n/a | Ruta realista para corredores piloto |
| 4 | INEGI imágenes alta resolución (imgar) | 0.30-0.80 m (catálogo, issue #4) | WMS lista cobertura | restringido a instituciones | no | Descartada salvo convenio |
| 5 | Maxar/Vantor Open Data | no declarado en la página | sin evento en Hermosillo/Sonora hallado | CC BY-NC 4.0 | sí (S3 anónimo) | Licencia compatible (no comercial) pero sin cobertura |
| 6 | Sentinel-2 / Landsat | 10 m / 30 m | total | abierta | sí | Solo contexto; inservible para medir calles |
| 7 | Datasets etiquetados (SROADEX, etc.) | n/d | España | CC BY 4.0 | sí | Preentrenamiento, no sirve para medir Hermosillo |

## 1. OpenAerialMap (verificado)

- Registro AWS: https://registry.opendata.aws/openaerialmap/ — licencia declarada **CC BY 4.0**, "con atribución como contribuyentes de Open Imagery Network". Acceso anónimo: `aws s3 ls --no-sign-request s3://oin-hotosm-prod/` (us-east-1); navegable en https://oin-hotosm-prod.s3.amazonaws.com/. Cita sugerida: "OpenAerialMap on AWS was accessed on DATE from https://registry.opendata.aws/openaerialmap".
- Consulta STAC `https://api.imagery.hotosm.org/stac/search?bbox=-111.2,28.9,-110.8,29.25&limit=50` (2026-12-01): 5 resultados; 4 son tiles DEM Copernicus 30 m (no son imagen) y **1 imagen**:
  - ID `5e223b4e50259f000541fc3c`, título "akiwik,i", fecha 2020-01-17, **GSD 0.0746 m**, licencia CC-BY-4.0, proveedor "tirogue", EPSG:3857.
  - Huella (meta.json): bbox [-110.956421, 29.03546, -110.950241, 29.040262], es decir ~0.6 km x ~0.5 km (~0.3 km2) dentro de Hermosillo. La API antigua (`https://api.openaerialmap.org/meta?bbox=...`) devolvió el mismo único resultado.
  - GeoTIFF: https://oin-hotosm-prod.s3.amazonaws.com/5e223b0250259f000541fc3a/0/5e223b0250259f000541fc3b.tif (tamaño en meta: 21 102 668, unidad no declarada). Metadatos: `5e223b0250259f000541fc3b_meta.json` en la misma carpeta.
- Limitaciones: cobertura minúscula; "platform: satellite" es incoherente con 7.5 cm (probablemente dron, NO VERIFICADO); fecha 2020; georreferenciación no validada; la licencia debe revisarse por imagen (FAQ: https://docs.imagery.hotosm.org/about/faq/). Un solo resultado refleja solo este catálogo en esta fecha, no que no existan otras imágenes abiertas.
- Descarga automática: permitida técnicamente (S3/HTTPS/STAC) y por CC BY con atribución. Guía: https://docs.openaerialmap.org/browser/user-guide/
- Uso recomendado: fixture real de validación y de etiquetado (7.5 cm permite distinguir asfalto/concreto/banqueta); atribuir a "tirogue / OpenAerialMap, CC BY 4.0".

## 2. IMPLAN Hermosillo / Ayuntamiento

- Sitio: https://implanhermosillo.gob.mx/ ; su manual de organización 2023 (citado en issue #4) indica que mantiene cartografía/SIG municipal.
- Búsqueda web 2026-12-01 ("ortofoto Hermosillo datos abiertos IMPLAN ortofotografía resolución"): no apareció ninguna ortofoto publicada, GSD ni licencia. **NO VERIFICADO** que exista descarga pública ni portal de datos abiertos municipal con ortofotos.
- Es la vía con más probabilidad de dar cobertura completa a <=0.30 m con derechos documentados. Requiere solicitud formal (texto abajo; amplía el borrador del issue #11).

## 3. Maxar / Vantor Open Data

- https://registry.opendata.aws/maxar-open-data/ : licencia **CC BY-NC 4.0**; S3 `maxar-opendata` (us-west-2), acceso anónimo (`aws s3 ls --no-sign-request s3://maxar-opendata/`), COG en rejilla; publica solo "en respuesta a activaciones" (desastres). La página no declara GSD.
- Búsqueda 2026-12-01: ningún evento en Sonora/Hermosillo. NASA menciona el cambio de nombre a Vantor (https://www.earthdata.nasa.gov/data/alerts-outages/vantor-archive-imagery-added-satellite-data-explorer). Revisar periódicamente https://maxar.com/open-data. La licencia NC es compatible con el uso personal no comercial de PLATINUS (con atribución), pero hoy no hay cobertura conocida.

## 4. INEGI

- Catálogo imgar (0.30-0.80 m): ya evaluado en issue #4; acceso sin costo solo para instituciones, no abierto. La página https://www.inegi.org.mx/temas/imagenes/imgar/ no devolvió detalles al extraerla hoy (contenido dinámico).
- Ortofotos digitales propias de INEGI: la búsqueda solo confirma escalas 1:20 000/1:10 000 (manual SNIEG) y un continuo antiguo a ~3 m. **No se verificó** GSD, año ni descarga para Hermosillo (https://www.inegi.org.mx/temas/imagenes/ortoimagenes/ no devolvió contenido útil). Es probable que sea >0.5 m: insuficiente para anchos de calle salvo confirmación. Términos INEGI: https://www.inegi.org.mx/inegi/terminos.html (permiten reuso con atribución, según issue #4).

## 5. Sentinel-2 / Landsat

10 m / 30 m: no resuelven carriles ni camellones. Solo contexto. (No se consultó su catálogo en esta investigación.)

## 6. Datasets etiquetados de pavimento (para entrenar, no para medir)

- **SROADEX** (Zenodo 2022): https://zenodo.org/records/6482346 — **CC BY 4.0**; 777 599 teselas PNG 256x256 (83.8 GB; máscaras aparte, `1-Road-Masks.zip` 304.9 MB); ortoimágenes del CNIG de España (~8 650 km2). Las máscaras se rasterizan desde ejes viales vectoriales (clase "carretera"; no distinguen asfalto vs concreto y son aproximadas). GSD no declarado en la página. Útil solo para preentrenar "calzada vs. no calzada".
- Zenodo 11494833 (Palencia, ES; test de 18 M px clase "Road"; CC BY 4.0 según resultado de búsqueda, no abierto en detalle): https://zenodo.org/records/11494833
- DLR-SkyScapes (incluye "paved/non-paved road"; licencia NO VERIFICADA): https://www.dlr.de/en/eoc/about-us/remote-sensing-technology-institute/photogrammetry-and-image-analysis/public-datasets/dlr-skyscapes ; LandCover.ai (licencia NO VERIFICADA aquí): https://arxiv.org/pdf/2005.02264
- Ninguno distingue asfalto vs concreto hidráulico de Hermosillo: hacen falta etiquetas locales (ver issue #11).

## Pasos concretos para el usuario

1. Enviar la solicitud a IMPLAN (texto abajo) por correo/oficio y, en paralelo, como solicitud de acceso a la información en la Plataforma Nacional de Transparencia (https://www.plataformadetransparencia.org.mx/; URL no abierta en esta investigación). Guardar el acuse.
2. Mientras tanto, usar la imagen OAM de 7.5 cm (enlace arriba) como fixture de prueba, con atribución.
3. Si tiene acceso a un dron, volar 2-3 corredores piloto (3-5 cm bastan para etiquetar y validar) y subirlos a OAM (CC BY) o conservarlos privados.
4. Revisar cada mes https://maxar.com/open-data y repetir la consulta STAC de OAM: `curl -fsSG 'https://api.imagery.hotosm.org/stac/search' --data-urlencode 'bbox=-111.2,28.9,-110.8,29.25' --data-urlencode 'limit=100'`.
5. No automatizar descargas de teselas de Google/Bing/Mapbox/Esri (prohibido por AGENTS.md).

## Texto de solicitud a IMPLAN Hermosillo (para enviar; NO enviado)

> Asunto: Solicitud de ortofotografía georreferenciada de la mancha urbana de Hermosillo
>
> Instituto Municipal de Planeación Urbana y del Espacio Público de Hermosillo:
>
> Con fundamento en el derecho de acceso a la información pública (art. 6 constitucional y la ley de transparencia aplicable en Sonora), solicito:
> 1. Ortofotografía o imagen aérea/satelital georreferenciada más reciente de la mancha urbana (o de los corredores viales del anexo), en GeoTIFF/COG RGB, con resolución de 30 cm/píxel o mejor, indicando sistema de coordenadas y precisión posicional.
> 2. Metadatos: fecha(s) de captura, sensor/plataforma, proveedor, cobertura y zonas con huecos.
> 3. Condiciones de uso: autorización para (a) procesamiento automatizado con visión computacional y entrenamiento de modelos locales, (b) generación de polígonos y estadísticas derivadas (m2 de carpeta asfáltica), (c) inclusión de extractos en reportes internos y (d) requisitos de atribución. El uso es interno y sin fines comerciales; no se redistribuirá la imagen original.
> 4. Si no puede entregarse la cobertura completa: una muestra autorizada de al menos un corredor vial, o la indicación de la dependencia que posea el material.
> 5. Si existe costo, el tarifario y el procedimiento.
>
> Agradezco su respuesta a [CORREO]. Atentamente, [NOMBRE, TELÉFONO].

Alternativas si IMPLAN no responde (ninguna verificada como poseedora de ortofotos): Catastro municipal, Obras Públicas estatal/municipal, UNISON, Protección Civil; mismo texto adaptado.

## Pendiente / no verificado

GSD, año y descarga de ortofotos propias de INEGI para Hermosillo; existencia de datos abiertos municipales de imagen; licencias de DLR-SkyScapes y LandCover.ai; otras imágenes OAM fuera del bbox consultado (-111.2,28.9,-110.8,29.25); cualquier cifra de exactitud (no se afirma ninguna).
