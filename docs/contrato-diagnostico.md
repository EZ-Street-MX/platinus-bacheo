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

## Cobertura de fotos por estación (`<slug>_cobertura.geojson`, todas las prioritarias)
- `FeatureCollection` de `Point` WGS84, uno por estación de 50 m y calzada OSM (sentido `A→B`, `B→A` o `ambos`; sin enlaces/glorietas), de `scripts/calle_lote.py`.
- `properties`: `estacion` (`<way>:<m>`), `sentido`, `con_foto` (bool: foto Mapillary 2023+ a ≤25 m del punto), `n_fotos`, `fecha_mas_reciente`.
- Los `<slug>.geojson` de ancho solo existen donde `pct_cubierto ≥ 50`; calzada única (doble sentido o sin opuesta a <60 m): `ancho_m` = ancho de esa calzada, `camellon_m` null. Resumen por vía: `docs/evaluacion/mapa_resumen.csv`.
