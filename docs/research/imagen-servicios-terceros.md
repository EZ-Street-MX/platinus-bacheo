# Servicios de imagen de terceros (ArcGIS Online/Hub, GeoNode, GeoServer, CSW) — 2026-12-04
Resultado: **0 servicios viables**. Ninguna capa pública de imagen ≤1 m, 2015+, con licencia abierta cubre Hermosillo.
Peticiones reales (Esri World Imagery/Wayback excluidos por regla legal; no se tocaron).

## ArcGIS Online (www.arcgis.com/sharing/rest/search)
- `q=Hermosillo` = 111 ítems (ninguno imagen reciente); consultas con varias palabras ("Hermosillo ortofoto") dan 0 (AND estricto).
- Barrido de ~25 términos (ortofoto, ortomosaico, orthophoto, imagery, drone, INEGI, CONAGUA, SPOT, Maxar…) × tipos
  Image/Map/Tile/WMS/WMTS/Imagery Layer, filtrado por extensión que cubra Hermosillo (-111.1..-110.85, 28.95..29.2): 5 ítems, ninguno útil:
  `indihum14gw-Rio-Sonora` (4fd643fb…, CONABIO índice de impacto humano 2014, ráster temático, licencia "None"); `SonoranVHI`
  (PuenteAdmin, índice de vegetación); 3 sin relación (Map-a-thon, vías de Utah).
- Propietario `HERMOSILLO` (municipio, 10 ítems): solo Web Maps de obras 2016–2017 (vectores; sin ortofoto). IMPLAN/Sonora/UNISON/CONAGUA: 0 ítems de imagen.
- Hub (hub.arcgis.com/api/v3/datasets, 8 consultas): ortofotos de Eslovaquia, Dinamarca, Suecia, etc.; ninguna de México. Licencia casi siempre "none/custom" (= dudosa, no viable).
- Términos ArcGIS Online: ítems públicos sin licencia declarada no confieren uso abierto → marcados no viables aunque existieran.

## GeoNode CentroGeo (idegeo.centrogeo.org.mx)
- API v2 (`resources?search=`): "Hermosillo" 121 recursos, todos vectoriales/temáticos; GetCapabilities WMS: 121 capas, 0 de ortofoto/satélite.
- CSW (`/pycsw/csw`) responde, sin registros de imagen al buscar "ortofoto".

## GeoServer CONABIO (geoportal.conabio.gob.mx; solo http, https no conecta)
- GetCapabilities: 392 capas. Imagen: `cnb:OrtoUtmInegiPyramid` / `OrtoUtmMosaicTif` (ortofotos INEGI UTM 11, bbox -116.9..-115.3, 31.7..32.0 =
  Baja California, no Hermosillo; sin fecha ni licencia en metadatos); mosaicos INEGI 1:250 000/1:1 000 000 (resolución gruesa).
- /csw no existe en este host (404).

## Conclusión
Sin tesela de prueba (nada viable; `data/recientes/` sin cambios). Confirma el panel (docs/research/panel-imagenes.md): base sigue INEGI 2010 1 m.
Re-sondeo trimestral: repetir `s3.py`-style barrido (búsqueda por extensión) en ArcGIS Online/Hub; vigilar publicación del vuelo Catastro 2022.
