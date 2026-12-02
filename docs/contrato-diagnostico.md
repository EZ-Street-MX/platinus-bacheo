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
