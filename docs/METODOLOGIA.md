# Metodología de cálculo — PLATINUS

Versión 1 (Etapa 1–2): **geometría cartográfica OSM + ancho por segmento**. Etapa 3 añadirá polígonos reales
por segmentación de ortofotos y reemplazará el ancho modelado donde exista imagen válida.

## 1. Identificación de la vialidad
1. Normalizar nombre (minúsculas, sin acentos, quitar tipo: bulevar/boulevard/blvd/avenida/av/calle/calzada/periférico…).
2. Overpass: `way["highway"]["name"~<regex tolerante a acentos del token más distintivo>,i](area Hermosillo)`.
3. Agrupar por `name` exacto, puntuar con `rapidfuzz.token_set_ratio` contra la entrada. Mejor candidato = resultado;
   resto = alternativas mostradas al usuario. Puntuación < 80 → advertencia "coincidencia dudosa".
4. Clases incluidas: motorway…tertiary, unclassified, residential, living_street, *_link. Excluir footway, cycleway, service (salvo petición).

## 2. Trayectoria, sentidos e inicio/fin
- Cada `way` con `oneway=yes` es una calzada de un sentido (vialidades con camellón = dos ways paralelos → el camellón
  queda **fuera** automáticamente). `oneway=no`/ausente: calzada de doble sentido.
- Eje principal: PCA de todos los nodos proyectados. Sentido de cada way oneway = signo del producto punto de su vector
  inicio→fin con el eje (A→B o B→A).
- Longitud por sentido = Σ longitudes de ways de ese sentido (doble sentido cuenta en ambos). `*_link` no suma a sentidos.
- Longitud de corredor = promedio de ambos sentidos (si solo hay doble sentido = su longitud).
- Inicio/fin = nodos extremos sobre el eje; cruce inicial/final = vía con nombre distinto que comparte el nodo más cercano
  al extremo (≤ 60 m); si no hay, "sin cruce identificado".

## 3. Ancho efectivo por segmento
Prioridad de fuente (se registra cuál se usó en cada segmento):
1. `width` (m) de OSM → confianza **media**.
2. `lanes` × ancho de carril → confianza **baja** (ancho de carril es supuesto).
3. Sin `lanes`: carriles por defecto según clase (primary/trunk 3 por sentido... ver `config.py`) → confianza **muy baja**.
Ancho de carril: parámetro `ancho_carril_m` (defecto 3.10 m) con rango de sensibilidad [2.70, 3.50] m, basado en NOM-004-SEDATU-2023 (ver issue #5 y `config.py`).
**Estos valores son supuestos configurables, no mediciones**; deben calibrarse con medición de campo/ortofoto.
Incertidumbre reportada = resultado con ancho mínimo y máximo del rango (no es un intervalo estadístico).

## 4. Superficie
- Proyección: EPSG:32612 (UTM 12N). Densificar a 2 m, buffer por segmento `ancho/2` con `cap_style=flat`, `join_style=mitre`.
- `unary_union` de todos los buffers → bruto sin doble conteo (incluye intersecciones con la vialidad una sola vez).
- Exclusiones v1: geometrías OSM de `area:highway`, `landuse=grass`, `leisure=park`, isletas (`area=yes` + `highway=pedestrian`/`footway`)
  que intersecten el bruto; se restan y se reportan por tipo.
- Material: `surface=asphalt` → asfalto; `concrete*` → concreto hidráulico (excluido, reportado aparte);
  `paved`/ausente → **material no confirmado** (reportado aparte, no se suma al neto asfáltico).
- Varias vialidades: unión global; el área compartida (intersección entre vialidades) se asigna a la primera de la lista y se
  reporta como "compartida" en la segunda.

## 5. Segmentación
Cortar cada calzada cada N m (100 ó 500) → tabla: km inicial, sentido, carriles, ancho, fuente, material, área.

## 5b. Medición por imagen: calzada vs. pavimento contiguo (v3, `platinus/calzada.py`)
Heurística, calibrar con validación (parámetros en `config.py`). El segmentador marca como asfalto también
estacionamientos y patios contiguos; `asfalto_m2` debe ser solo la calzada. El ancho de OSM (`lanes`) subestima
calzadas reales (v2 lo usó como tope y recortó carriles exteriores), así que **el ancho se mide en la imagen**:
1. **Cota superior de seguridad** (`medicion.cotas_calzada`): semiancho = ancho OSM (`width` o carriles ×
   `ANCHO_CARRIL_MAX_M`)/2 + `MARGEN_COTA_M` (8 m). No es el ancho, solo el máximo que un transecto puede recorrer.
2. **Transectos** perpendiculares al eje de cada vía del corredor (incluye `*_link` y cruces del mismo nombre) cada
   `PASO_TRANSECTO_M`: longitud de asfalto contiguo por lado desde el eje, tolerando huecos ≤ `HUECO_MAX_M`.
3. **Ancho robusto**: tope local = mediana móvil por lado (`VENTANA_ANCHO_M`) + `TOLERANCIA_ANCHO_M`. Ensanches
   persistentes (> ventana/2, p. ej. carril de giro) se conservan; picos cortos (estacionamientos, accesos) no.
   Calzada = unión de tiras recortadas ∩ asfalto detectado; el resto del asfalto es `pavimento_contiguo`.
4. `_contactos_anchos` solo ve asfalto dentro de la cota (evita ampliaciones/bultos por pavimento ajeno).
Salidas: `pavimento_contiguo_m2` (no suma a `asfalto_m2`), `geometrias_clases["pavimento_contiguo"]`, y
`ancho_calzada_m` (mediana/p10/p90 por vía, medido en imagen, no ancho OSM). Limitaciones: estacionamiento lateral
persistente (> ventana/2) cuenta como calzada; calles transversales de otro nombre quedan como contiguo; sin error
cuantificado aún.

## 6. Validación
Sin mediciones de referencia no se reporta precisión. Plan: medir manualmente (ortofoto/campo) secciones de Solidaridad y
comparar; registrar en `docs/VALIDACION.md`. Meta < 5 % solo si se demuestra.

## 7. Independencia de la medición por imagen respecto del ancho supuesto
- Los anchos nominales (NOM/OSM) solo definen la zona de análisis (+`MARGEN_ZONA_M`) y el prior de conectividad. Experimento sintético (`tests/test_precision_zona.py`, GSD 0,5 m): calzada real de 4, 7, 14 y 20 m con nominal 7 m se mide dentro de 1 % de lo pintado; el prior (solo exige >=5 px de solape con el eje) no sesga.
- Riesgo real: asfalto a más de ~25 m del borde nominal (plazas, glorietas, ensanches) se recortaba en silencio (plaza de 60x86 m: se perdían ~3700 m² de ~19 000 en el caso sintético).
- Corrección: si asfalto con extensión > `ANCHO_CRUCE_MAX_M` (20 m) toca el borde de la zona (fuera de los extremos del corredor; las calles transversales no cuentan), la zona crece localmente `MARGEN_ZONA_M` allí, hasta `MAX_EXPANSIONES_ZONA` (3) veces. Si aun así toca, bandera `asfalto_toca_borde_zona` y advertencia. El resultado reporta `ampliaciones_zona`.
- Límites: solo es verdad sintética; las constantes son heurísticas sin calibrar con ortofoto real. Asfalto ancho pegado a los extremos del corredor no se amplía (se ignora ese contacto) y las calles transversales siguen cortadas a ~25 m del borde.
