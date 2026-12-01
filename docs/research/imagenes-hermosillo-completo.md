# Imagen aérea para toda la mancha urbana de Hermosillo

Revisión del 1 de diciembre de 2026 para análisis local no comercial con PLATINUS.
El objetivo es un GeoTIFF ortorrectificado, con GSD nativo de hasta 0.50 m
(idealmente 0.30 m) y permiso de procesamiento y generación de polígonos.
La resolución publicada del sensor, el nivel de zoom y la fecha de publicación
del mosaico deben distinguirse del tamaño de píxel nativo y la fecha de captura.

**Resultado.** La revisión encontró una vía municipal para solicitar la imagen.
La existencia de un archivo que cubra toda la ciudad a esa resolución, su
fecha, costo y autorización de uso siguen sin verificar.

| Orden | Fuente | Cobertura, GSD y fecha | Reutilización y costo |
|---|---|---|---|
| 1 | IMPLAN y Catastro Municipal | Consultar inventario de vuelos y mosaicos de toda la mancha urbana. GSD y fecha sin verificar. | Solicitar copia digital y permiso escrito. Costo de reproducción y licencia sin verificar. [IMPLAN](https://implanhermosillo.gob.mx/) · [Catastro](https://catastro.hermosillo.gob.mx/) · [Transparencia](https://transparencia.hermosillo.gob.mx/portal/acerca-de/informacion-y-contacto) |
| 2 | INEGI, biblioteca y vuelos | Hay fichas de ortofoto de Sonora de 1 m (1:10 000) y 2 m (1:20 000). La carta H12D41 de Hermosillo de 1:50 000 incorpora imagen Digital Globe de 2019-12-12. GSD del insumo y descarga del GeoTIFF fuente sin verificar. El WMS de ortofotos ensayado sobre Periférico Sur entregó unos 6–7 m/px efectivos. | Revisar términos del producto concreto y derechos de insumos de terceros. Consultar índice de vuelos y pedir al INEGI claves de las hojas que cubran el polígono. [Fichas de Sonora](https://www.inegi.org.mx/app/mapas/default.html?ag=26&t=192) · [Carta H12D41](https://en.www.inegi.org.mx/contenidos/productos/prod_serv/contenidos/espanol/bvinegi/productos/geografia/imagen_cartografica/1_50_000/889463870135_geo.pdf) · [Índice de vuelos](https://www.inegi.org.mx/app/geo2/siiv/) · [Términos INEGI](https://www.inegi.org.mx/inegi/terminos.html) |
| 3 | SIG estatal, Protección Civil, UNISON, CONAGUA y SEDATU | Posibles vuelos o insumos para estudios urbanos y de riesgo. Archivo, fecha, GSD y huella urbana sin verificar. | Solicitar inventario, custodio y derechos de reutilización. Verificar si el contrato de origen permite entregar copias y autorizar derivados. |
| 4 | EarthView de Satellogic | Subconjunto óptico de 1 m, distribuido por regiones y fechas. El listado de regiones UTM 12N ensayado por PLATINUS no encontró muestras en Hermosillo. El GSD también supera el máximo del objetivo. | Descarga pública y CC BY 4.0 con atribución para el subconjunto Satellogic. Consultar catálogo STAC por huella y fecha antes de bajar imágenes. [Anuncio del proveedor](https://satellogic.com/2024/05/01/satellogic-open-source-release-a-large-dataset-of-high-resolution-imagery-for-ai-model-training/) · [Catálogo](https://registry.opendata.aws/satellogic-earthview/) |
| 5 | Umbra y Capella Open Data | Radar SAR de escenas seleccionadas. Huella, resolución por producto y fechas locales sin verificar. Sombras y desplazamientos radar dificultan trasladar un segmentador óptico. | Acceso abierto a las colecciones publicadas. Capella confirma CC BY 4.0. Comprobar licencia del activo Umbra. [Umbra](https://umbra.space/open-data/) · [Capella](https://www.capellaspace.com/legal/data-licensing) |
| 6 | NASA CSDA y ESA / Copernicus Contributing Missions | Escenas ópticas y SAR según misión y colección. Sin confirmar una colección accesible con cobertura urbana completa. | NASA indica autorización incluso para su nivel público en las FAQ. Copernicus distingue categorías de usuario y exige aceptar la licencia ESA para la mayoría de colecciones. Una cuenta personal permite iniciar el trámite; el permiso depende de la colección y la elegibilidad. [NASA CSDA](https://science.nasa.gov/earth-science/csda/faqs/) · [Copernicus CCM](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions) · [Categorías](https://dataspace.copernicus.eu/explore-data/data-collections/ccm-user-categories) |
| 7 | Planet Education & Research, NICFI y SkySat | Basic se orienta a PlanetScope, clase 3 m. SkySat ofrece productos clase 0.50 m. NICFI documenta mosaicos tropicales de monitoreo hasta enero de 2025. Cobertura de Hermosillo en NICFI y en el archivo SkySat sin verificar. | Basic requiere aprobación y afiliación académica elegible, y excluye SkySat. No se verificó un acceso gratuito de uso personal para SkySat. Verificar finalidad y huella antes de considerar NICFI. [Programa E&R](https://www.planet.com/industries/education-and-research/) · [Acceso SkySat](https://support.planet.com/hc/en-us/articles/360016382257-SkySat-data-and-Tasking-Dashboard-access-in-the-Education-and-Research-Basic-Program) · [Guía NICFI](https://assets.planet.com/docs/NICFI_User_Guide_ES.pdf) |
| 8 | Esri World Imagery y Wayback | Mosaico de referencia con cobertura global, resolución y fecha variables. Usar metadatos por escena para verificar el origen de cada zona. | El flujo documentado para exportar teselas está destinado a uso offline en ArcGIS. Esri limita a uso no comercial dentro de ArcGIS el flujo documentado de extracción de derivados. Una cuenta pública o gratuita no aporta autorización para descargar teselas y medir con PLATINUS. [World Imagery](https://www.arcgis.com/home/item.html?id=10df2279f9684e4a9f6a7f08febac2a9) · [Wayback Export](https://www.esri.com/arcgis-blog/products/arcgis-living-atlas/imagery/wayback-export) · [Extracción de entidades](https://www.esri.com/arcgis-blog/products/arcgis-living-atlas/imagery/learn-to-use-ai-to-extract-information-from-world-imagery) |

El ensayo previo de EarthView e INEGI WMS documenta la consulta de catálogo y la estimación de resolución efectiva. [Resultados](poc-earthview-inegi.md)

### Límites de Esri que afectan el flujo

La ficha de World Imagery declara «This layer is not intended to be used to export
tiles for offline». El servicio *for Export* habilita una operación específica
para paquetes offline de ArcGIS. El acuerdo general describe el uso offline
mediante paquetes Esri en aplicaciones licenciadas. Wayback conserva versiones
y admite la exportación dentro de ArcGIS bajo sus términos. La guía de extracción
de entidades limita el flujo descrito a «non-commercial use within ArcGIS».
Antes de usar esos datos en PLATINUS haría falta una autorización explícita del
proveedor aplicable a la cuenta, las capas y el flujo propuesto.
[Acuerdo Esri](https://www.arcgis.com/home/termsofuse.html) · [Servicio de exportación](https://www.arcgis.com/home/item.html?id=226d23f076da478bba4589e7eae95952) · [Guía de extracción](https://www.esri.com/arcgis-blog/products/arcgis-living-atlas/imagery/learn-to-use-ai-to-extract-information-from-world-imagery)

### Imágenes a nivel de calle

Mapillary publica sus imágenes bajo CC BY-SA y ofrece API y teselas vectoriales
de secuencias y puntos. KartaView ofrece un visor y API de fotos y secuencias.
Ambos requieren verificar la cobertura útil por tramo y fecha. Abrir el
visor en Hermosillo, localizar los corredores y revisar orientación y fecha
antes de usar fotos para confirmar material. La cobertura de toda la ciudad
y un porcentaje de corredores útiles siguen sin verificar. Esta consulta es
opcional para el cálculo de m² de calzada.
[Licencia Mapillary](https://help.mapillary.com/hc/en-us/articles/115001770409-CC-BY-SA-license-for-open-data) · [API Mapillary](https://github.com/mapillary/api-demo) · [KartaView](https://kartaview.org/)

### Solicitud municipal

1. Abrir el [portal municipal de Transparencia](https://transparencia.hermosillo.gob.mx/portal/acerca-de/informacion-y-contacto),
   seleccionar el formato de solicitud de acceso y pedir a la Unidad de
   Transparencia que turne la consulta a IMPLAN y Catastro. El portal publica
   `transparencia@hermosillo.gob.mx` para contacto.
2. Adjuntar un polígono KML o GeoJSON de la mancha urbana. Pedir el mosaico
   ortorrectificado más reciente en GeoTIFF o COG original, preferentemente RGB
   de hasta 0.30 m y admitir hasta 0.50 m. Si hay teselas, pedir su índice,
   huella, fechas de vuelo, GSD nativo, CRS, precisión horizontal, NoData y
   antecedente de licencia.
3. Pedir entrega digital y costo previo, e indicar que el uso será personal
   y no comercial. Solicitar confirmación escrita de que se permite almacenar
   los archivos localmente, procesarlos en PLATINUS y generar y conservar
   polígonos y mediciones derivados. Pedir que indiquen la atribución y los
   derechos de terceros, si existen.
4. Conservar el folio y la respuesta. Si la dependencia no custodia la imagen,
   pedir el nombre de la entidad que contrató el vuelo o tiene el archivo.
   Si entrega una muestra, verificar GSD y fecha por archivo y comprobar
   huella y NoData sobre los tramos antes de extrapolar cobertura al resto
   de Hermosillo.
