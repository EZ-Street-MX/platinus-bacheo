# Banco común de detección de carpeta asfáltica (#137)

Auditoría independiente: compara metodologías (motor actual, modelos OSS/fundacionales, híbridos) sobre las MISMAS ventanas
de ortofoto INEGI 2010 1 m. No desarrolla detección. Código: [`scripts/banco_comun.py`](../../../scripts/banco_comun.py);
test de código (solo sintético, no mide precisión): `tests/test_banco_comun.py`.

## Ventanas y partición (`particion.json`, congelada)
- 48 ventanas (47 sobre vías + 1 OAM) de 400×400 m (semilla 20261202) sobre 16 vías: Solidaridad, Quiroga, Navarrete, Colosio, Morelos, Luis Encinas,
  Monteverde, Lázaro Cárdenas, Francisco Serna, Periférico Sur, y 6 vías "cero histórico" (0 % medido en el lote #126:
  Paseo Río Sonora, Nayarit, José Carmelo, Camino del Seri, Mazatán, Quintana Roo; ya re-medidas tras corregir el bug) + la ventana
  sobre la huella OAM. Sin traslape entre ventanas; cada una dentro de una sola hoja INEGI.
- Partición **por calle** (hash con semilla, evita fuga entre ventanas vecinas): ajuste 22 ventanas / 8 calles; evaluación
  26 ventanas / 9 calles (incluye OAM). Ajustar parámetros solo con `ajuste`; reportar solo `evaluacion`.
- Vías cortas (Vado del Río, 277 m) no caben en una ventana y se omiten.

## Referencias: qué existe, independencia y límites
| Referencia | Qué aporta | Independencia / límites | Estado |
|---|---|---|---|
| OSM `area:highway=*` / `area=yes`+`highway` (Overpass, 2026-12-02) | polígonos de calzada | **Inexistente en Hermosillo**: 11 polígonos en toda la ciudad, 0 de calzada (isletas, banquetas, plazas peatonales) | descartada (resultado negativo) |
| Huellas de edificios OSM (extracto `sonora.osm.pbf`, 2026-11-19) | **solo negativos** seguros (asfalto ahí = FP) | Independiente del motor. Fecha ≠ imagen (2010): obra nueva sobre estacionamiento/calle 2010 sería un negativo falso. Se erosionan 1.5 m por desfase de registro. Cobertura OSM desigual: 23 de 48 ventanas tienen edificios en el entorno de 40 m (35 507 m² en total). Sin positivos: no da IoU ni error de superficie | usada |
| OpenAerialMap 6.5 cm, 2020-01-17 (id `5e223b4e…`, CC-BY, tirogue) | positivos y negativos en 1 ventana (corredor) | **No independiente del método**: la máscara se obtiene con el segmentador clásico a 0.325 m; difiere 10 años de la imagen INEGI (cambios reales). Mide *consistencia*, no verdad. n = 1 ventana (0.32 km² en toda la ciudad) | usada (n=1) |
| Datasets anotados (DeepGlobe, SpaceNet, OpenEarthMap) | sanidad de modelos | Otras ciudades/GSD 0.3–0.5 m; no son referencia de Hermosillo. SpaceNet (S3 público) accesible desde aquí; DeepGlobe/Zenodo/HF no accesibles. **No ejecutado**; no cuenta en las cifras | pendiente (solo sanidad) |
| Microsoft/Overture huellas | cruce de negativos | Overture ya descartada en `docs/research/poc-huellas-edificios.md`; no se añadió | no usada |
| Referencia externa propia (m² de licitaciones #117, polígonos) | positivos reales | Entrada `--ref-geojson` (FeatureCollection con `clase`=asfalto/no_asfalto). **Es la única vía a una cifra de precisión válida**; no existe aún | hook listo |

Conclusión de auditoría: hoy NO hay referencia independiente de positivos (asfalto) a escala; por tanto **no se puede afirmar
error de superficie < 5 %** ni ningún otro valor de error absoluto. Lo medible: falsos positivos sobre negativos seguros,
% incierto, criterio de color absoluto y consistencia vs OAM (n=1).

## Uso
```
export PLATINUS_DATA_DIR=<repo>/data PLATINUS_INDICE_OSM=<repo>/data/indice_hermosillo.sqlite
python -m scripts.banco_comun definir [--regenerar]          # solo si cambia el criterio; la partición está congelada
python -m scripts.banco_comun evaluar --metodo clasico --particion evaluacion --csv salida.csv
python -m scripts.banco_comun evaluar --metodo geojson:salida_unificada.json   # {"medido","inferido","incierto"} en 4326
python -m scripts.banco_comun resumen --csv salida.csv       # agregados con IC95 % (bootstrap de calles)
```
Segmentador propio: `evaluar_metodo(f, ventanas, extra_ref)` con `f(rgb HxWx3 uint8, prior bool, gsd) -> clases`
(códigos de `platinus.segmentacion`: 0 desconocido, 1 asfalto…). Una fila por (ventana, referencia) con: error de superficie
(m², %), IoU, precisión/recall, FP/FN m², distancia media simétrica de bordes (m), FP en negativos (m², %), superficie
inferida contradicha por la referencia (solo si el método entrega `inferido`), % incierto, % de "asfalto" claro/rojizo/verde
respecto al eje (criterio absoluto sin referencia), tiempo (s) y RAM pico (tracemalloc, MB). Métricas que requieren positivos
quedan vacías si la referencia no los tiene.

## Línea base: segmentador clásico actual (`resultados_clasico.csv`, 2026-12-02, motor `vision_banco._clasico`)
FP = asfalto predicho dentro de huellas de edificios (entorno de 40 m del eje); razón agregada de m²; IC95 % por bootstrap
de calles (conglomerados).
| Partición | Referencia | n ventanas / calles | Resultado |
|---|---|---|---|
| evaluación | huellas OSM | 26 / 9 | FP 24.9 % de los m² de huella (IC95 3.5–55.2 %) |
| ajuste | huellas OSM | 22 / 8 | FP 18.7 % (IC95 6.7–56.9 %) |
| evaluación | OAM 2020 | 1 / 1 | IoU 0.75, precisión 0.76, recall 0.98, superficie +28.9 %, borde 3.0 m (sin IC: n=1) |
- Lectura: el clásico marca como asfalto buena parte de techos grises (FP alto y muy variable entre calles; IC amplio por pocos
  m² de negativos por calle). El recall 0.98 con precisión 0.76 frente a OAM indica sobredetección, pero la referencia
  OAM es del mismo método y de otra fecha: orientativo, no una medida de error.
- El clásico nunca emite clase 0 (incierto) en el corredor: 0.0 % en las 48 ventanas, es decir, no declara incertidumbre.
- Recursos: 0.26 s por ventana, pico tracemalloc ≤ 42 MB (RSS de proceso ≈ 600 MB, dominado por cargar huellas OSM).
- Color absoluto: 13.5 % (evaluación) / 6.9 % (ajuste) del "asfalto" marcado es claro/rojizo/verde (indicador, no error).
- Limitación: las ventanas se centran en tramos de las vías indicadas, con mezcla de cruces y estacionamientos; no son una muestra
  aleatoria de la ciudad. No extrapolar a toda Hermosillo.

## Para comparar otro método
Mismas ventanas y partición, mismas referencias; reportar n y IC. Un método que mejore FP en huellas pero baje recall en OAM
debe mostrarse con ambas cifras. Pendiente para una precisión real: una referencia de positivos independiente (#117).
