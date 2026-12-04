# Contrato de diagnóstico del mapa (`/mapa.html`)

Cada categoría de `vialidades[0].geometrias_categorias` (medido, inferido, estimado, incierto, excluido) es:
- una geometría GeoJSON (formato actual; el mapa no muestra diagnóstico por polígono), o
- un `FeatureCollection` cuyos `properties` por polígono llevan el diagnóstico (preferido).

El mapa mezcla `categorias_meta[cat]` (modo, fuente, fecha) con las `properties` del polígono; las propias ganan.

| Propiedad | Tipo | Significado |
|---|---|---|
| `causa` | str | Por qué es incierto/rechazado: p. ej. `sombra`, `vehiculo`, `vegetacion`, `oclusion`, `sin_imagen`, `modelos_en_desacuerdo`, `imagen_antigua` |
| `metodos` | list[str] o dict | Métodos intentados (`["u-net","sam2","multitemporal"]`) |
| `acuerdo` | dict | Veredicto por modelo (`{"u-net":"asfalto","sam2":"sombra"}`) o `{"acuerdo": 0.6}` |
| `confianza` | float 0–1 | Confianza del veredicto de la categoría; no es precisión medida |
| `fuente`, `fecha` | str | Imagen usada (anula la de `categorias_meta`) |
| `modo` | str | Cómo se obtuvo |

Todas son opcionales. Ausente en un polígono incierto se muestra «sin diagnóstico». Sintético ≠ real: marque `modo: "SINTÉTICO"`.

## Versiones de motor y caché
- Resultado completo guardado en `DATA_DIR/resultados/<motor>/<vialidad>.json` (JSON de `unificada.medir_auto`).
- `<motor>` = `PLATINUS_MOTOR` si existe; si no, `<versión>+c<CACHE_VERSION>-<hash de config>` (cambia al cambiar el algoritmo).
- `GET /api/mapa/vialidades` lista vialidades y motores; `GET /api/mapa/resultado?nombre=&motor=[&calcular=true]` lee la
  caché (404 si falta; solo `calcular=true` recalcula y guarda). Para fijar el «motor anterior» antes de cambiar el código:
  `python -m platinus.mapa "Nombre" resultado.json --motor anterior`. Demo sintética: `python -m scripts.demo_mapa`.
- Comparación: `/mapa.html?via=Nombre&a=anterior&b=nuevo` (superpuesto o lado a lado).

## Ancho actual por fotos de calle (Mapillary 2023+)
- Entrada: `DATA_DIR/resultados/mapillary/<slug-via>.geojson` (`metodo:"imagen"`) y `<slug-via>_3d.geojson` (`metodo:"sfm"`); `<slug>` = `mapa._etiqueta(nombre)`.
  `FeatureCollection` WGS84, un Feature `LineString` por tramo de 50 m con `ancho_m`, `ancho_min_m`, `ancho_max_m`, `fecha_mas_reciente`,
  `n_fotos`, `metodo`, `confianza` (0–1), `material` (opcional). Tramo sin foto reciente: `n_fotos` 0 o `ancho_m` nulo (se pinta en la capa de cobertura).
- `docs/evaluacion/mapillary_cobertura.csv`: cobertura por vía (columnas libres; la API las devuelve tal cual).
- `GET /api/mapa/mapillary/vias` → `{vias:[{via,metodos}], cobertura:[...]}`; `GET /api/mapa/mapillary?via=&metodo=imagen|sfm[&comparar=false]`
  → el GeoJSON; 404 si no existe.
- Comparación: si hay resultado del motor en caché (`anterior`, si no el vigente) se añaden `ancho_motor_2010_m` (área medido+inferido en
  ventana de ±30 m con extremos planos ÷ longitud del tramo), `dif_m`, `dif_pct` y `motor_comparado`. Es solo comparación de dos fuentes, no validación.
- El mapa avisa la fecha de cada fuente (motor: imagen ~2010; fotos: 2023+). Sintético ≠ real: marque `modo`/`SINTÉTICO` en las propiedades.

## Interfaz del mapa (`/mapa.html`)
- Buscador con autocompletado: las 51 prioritarias + toda vía con resultado o fotos en caché (`GET /api/mapa/vias`). Boulevard/Bulevar se tratan como la misma vía.
- Al elegir: polígonos 2010 (motor `anterior` si existe), fotos 2023+ (ancho), cobertura (`<slug>_cobertura.geojson`: tramos con `n_fotos` y
  `fecha_mas_reciente`; `GET /api/mapa/mapillary/cobertura?via=`) y zoom. Resumen: `GET /api/mapa/via/resumen?via=[&motor=]` (m² por categoría con
  fecha/fuente, % de tramos con foto 2023+, ancho mediano fotos vs 2010, advertencias; siempre incluye «sin validación independiente < 5 %»).
- Vista «Ciudad»: `GET /api/mapa/ciudad` devuelve `docs/evaluacion/mapa_resumen.csv` con las columnas que tenga (la columna `via`, `vialidad` o `nombre`
  enlaza a la vía; tabla ordenable). Sin el CSV, muestra solo la disponibilidad de datos por vía.
- Exportar: `GET /api/mapa/via/exportar?via=&formato=kml|csv` (KML: polígonos por categoría y tramos de fotos con ancho; solo visor Google Earth).
- Prueba e2e con datos sintéticos: `python -m scripts.e2e_mapa_mly <carpeta_capturas>`.
## Cobertura de fotos por estación (`<slug>_cobertura.geojson`, todas las prioritarias)
- `FeatureCollection` de `Point` WGS84, uno por estación de 50 m y calzada OSM (sentido `A→B`, `B→A` o `ambos`; sin enlaces/glorietas), de `scripts/calle_lote.py`.
- `properties`: `estacion` (`<way>:<m>`), `sentido`, `con_foto` (bool: foto Mapillary 2023+ a ≤25 m del punto), `n_fotos`, `fecha_mas_reciente`.
- Los `<slug>.geojson` de ancho solo existen donde `pct_cubierto ≥ 50`; calzada única (doble sentido o sin opuesta a <60 m): `ancho_m` = ancho de esa calzada, `camellon_m` null. Resumen por vía: `docs/evaluacion/mapa_resumen.csv`.

## Exportación de las vías prioritarias (#141)

```sh
python -m scripts.exportar_ciudad
```

Lee `DATA_DIR/resultados/{nuevo,mapillary,sentinel2}` y genera
`DATA_DIR/exportes/platinus_hermosillo.{gpkg,kml}` y
`docs/evaluacion/ciudad_resumen.csv`. Se puede indicar otro directorio con
`--resultados` y otras salidas con `--destino` y `--resumen`. GeoPackage
usa Fiona en el entorno GIS. Ambos mapas salen en EPSG:4326. Los cálculos
geométricos usan UTM 12N. No se consulta la red.

El resumen conserva las 51 vías y deja campos vacíos cuando falta su
fuente. `pct_incierto` usa medido + inferido + estimado + incierto como
denominador. La causa dominante tiene la mayor superficie diagnosticada.
La cobertura Mapillary usa estaciones con indicador `con_foto`; el ancho
histórico usa los tramos con ancho fotográfico disponible y asfalto
medido o inferido en la misma ventana. El porcentaje Sentinel-2 excluye
tramos sin datos. Las fechas provienen de la metadata de entrada. Las
capas Sentinel-2 y Mapillary pueden quedar vacías. Un conjunto sin
geometrías en ninguna capa genera un error y no escribe archivos.
