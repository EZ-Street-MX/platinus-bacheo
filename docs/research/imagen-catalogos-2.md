# Imagen reciente (<10 m, >2010) — catálogos CNES, Source Cooperative, STAC Index (2026-12-04)
bbox Hermosillo -111.10,28.98,-110.85,29.20. Peticiones reales desde la nube. **Resultado: nada viable.**

## 1. SPOT World Heritage (regards.cnes.fr) — NEGATIVO / no verificable
- Host responde (portal REGARDS OSS, GPL-3), pero toda la API (`/api/v1/rs-catalog/stac`, `/stac/search`, `rs-access-project`) devuelve
  **403 Access Denied** sin sesión; `rs-admin/projects/public` redirige (302). No hay STAC/REST anónimo: requiere cuenta/token.
- No pude consultar escenas 2011-2015 ni GSD. Antecedente (panel P3, no reverificado): SPOT 5 WH es 10-20 m (2.5 m supermode no
  se libera) y SPOT World Heritage cubre sobre todo 2002-2015 con licencia CNES de uso no comercial previo registro.
- Aun con cuenta, el flujo sería descarga vía formulario (sin API pública confirmada) y 10 m no mejora la base INEGI 1 m.

## 2. Source Cooperative — NEGATIVO
- `source.coop/sitemap.xml`: 658 productos. Coincidencias de ortofoto/VHR: ninguna en México (solo Italia AGEA/mindearth, Canadá d4c,
  Filipinas, EE.UU. NAIP/TN/Kentucky, Santa Lucía, Noruega, Riyadh). Sin Satellogic, sin NICFI.
- `maxar/maxar-opendata` (índice parquet 14 979 escenas, 2023): **0 escenas** con el bbox y 0 en el rectángulo de México (-119..-86, 14..33).
- `earthgenome/earthindeximagery`, `sentinel2-temporal-mosaics`: Sentinel-2 10 m. `planet/*` (tanager 30 m hiperespectral,
  skyscraper PlanetScope ligado a noticias, eventos de sismo): sin cobertura ni resolución útil.
- Listado S3 anónimo funciona en `data.source.coop/<cuenta>/<producto>/?list-type=2`.

## 3. STAC Index (stacindex.org/api/catalogs, 153 catálogos; 48 API públicas)
- Con bbox + `limit=50` respondieron: Earth Search (GSD 30 → S2/Landsat/S1, 10 m), OpenAerialMap (0.075 m: la tesela 2020 ya
  usada como referencia, y COP-DEM 30 m), Kentucky 0, Panoramax 0; Planetary Computer y Copernicus DSE: 400 (ya vistos: nada <10 m).
- ~40 catálogos siguen bloqueados (403 del proxy). Ninguno es VHR sobre México por su descripción: se listan solo los que *podrían*
  tener algo ≤5 m y habría que permitir: `stac.earthgenome.org` (S2 10 m), `api.fotoshi.com` y `aerialdataset.com` (drones comerciales,
  licencia escrita), `geoservice.dlr.de` (TanDEM/RapidEye no abierto), `stac.pgc.umn.edu` (DEM polar), `landsatlook.usgs.gov` (30 m),
  `api.stac.teledetection.fr`, `stac.d2s.org`. Expectativa: 0 útiles; no vale la pena permitirlos.

## Conclusión
Sin escena de prueba descargada (no hay candidato). Confirma el panel: base INEGI 2010 1 m con incertidumbre explícita.
Único camino abierto en REGARDS: cuenta gratuita propia del usuario (condición 1 lo desaconseja) y solo daría 10-20 m.
