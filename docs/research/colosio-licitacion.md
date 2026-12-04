# Diagnóstico del exceso de v7 en Blvd. Colosio (Solidaridad–Quintero Arce) vs contrato 2018 — 2026-12-03

Referencia única (n=1; no se ajusta el motor a ella): contrato CompraNet 1938233, "Rehabilitación de 1,308 ml de colector
y 41,366.00 m² de recarpeteo sobre el Blvd. Colosio entre Blvd. Solidaridad y Blvd. Carlos Quintero Arce", importe
$30.85 M, 2018-09-28 a 2020-03-01 (`data/licitaciones/compranet_hist/q_Hermosillo_m2.json`). v7 en el tramo (km 4.286–6.218
del eje del motor, 1,932 m): **53,327 m²** (+28.9 %); 27.6 m/m frente a 21.4 m/m del contrato; exceso 11,961 m².
Reproducible: `scripts/licitaciones_cruce.py` (recorte) y `scripts/componentes_vias.py` (51 vías, `docs/evaluacion/colosio_componentes_51.csv`).
Recortes de ortofoto INEGI 2010 con contorno v7 (rojo) y calzada nominal OSM (cian): `docs/evaluacion/casos_colosio/`.

## 1. Descomposición de los 53,327 m² (geometría v7 en el tramo)
| Componente | m² | Evidencia |
|---|---|---|
| Calzadas principales (2 sentidos, one-way OSM, 3 carriles, `surface=concrete` en OSM) | ≈ 53,000 (99.3 %) | 52,958 m² a ≤ 10 m del eje de Colosio; solo 368 m² entre 10 y 15 m; nada > 15 m |
| Camellón central | **excluido** (no suma) | ejes OSM separados 13–22 m; hueco entre calzadas sin asfalto (mediana de huecos por transecta 3.0 m, calzadas de 12.5–14 m); en km 5.90 el camellón arbolado/tierra queda fuera del contorno rojo |
| Laterales / vías de servicio paralelas | ≈ 0 | no hay asfalto detectado a > 15 m del eje; en el recorte km 5.90 la vía paralela al sur no entra |
| Accesos, estacionamientos, gasolineras, bahías | ≈ 0 (≤ 122 m² en 23 fragmentos < 500 m²) | 3 polígonos grandes (25,752 + 14,557 + 12,896 m²) = 99.8 %; accesos `service` (drive/parking) tocando la vía: 194 m² en toda la vía |
| Bocacalles (asfalto de la propia calzada dentro de la huella de vías transversales OSM: 46 cruces, ancho nominal por clase) | ≈ 4,500 (8.4 %); 3,700 si se excluyen los `service` | por clase: primary/secondary/tertiary 1,732; primary_link 981; residential 832; service 931. No son "stubs" de transversales: v7 no incluye asfalto de calles laterales, solo el cruce de la calzada principal |
| Área marcada concreto por OSM (calzada bruta nominal 3 carriles × 3.1 m) | 36,739 (no se resta del asfalto v7) | v6/v7 etiquetan la calzada `concreto` por etiqueta OSM; contrato es recarpeteo asfáltico: etiqueta OSM errónea o desactualizada |

El exceso **no está localizado**: es un ancho de sección mayor que el del contrato en todo el tramo.
- Ancho equivalente por rebanada de 25 m: p5/p25/p50/p75/p95 = 21.1 / 23.7 / 28.1 / 30.2 / 34.3 m; mediana fuera de bocacalles 30.0 m.
- Por calzada ≈ 13.8 m (v7) frente a 10.7 m (contrato) y 9.3 m (OSM nominal, 3 × 3.1). Distribución simétrica alrededor
  de cada eje (entre ejes/borde interno 7,923 m² y borde externo 7,538 m² a > 5.25 m del eje): ensanche físico de la
  calzada, no inclusión de camellón.
- Verificación en imagen (km 5.90, GSD 1.0 m, 2010): calzadas de ≈ 12.6 y 12.4 m de pavimento oscuro (63 y 62 px a 5×).
  **El contorno v7 coincide con el pavimento visible**; el motor mide el pavimento físico de 2010 con ±1 m por borde.
- Coincidencia (n=1, no usar como calibración): el área a ≤ 6 m del eje de cada calzada es 42,284 m² (+2.2 % vs contrato).

## 2. ¿Qué incluye un recarpeteo?
No se encontró norma citable accesible: el anexo de conceptos del contrato está en CompraNet (sin acceso, ver
`referencia-licitaciones.md`). La norma SCT N-CTR-CAR-1-04-006 no pudo consultarse desde el entorno; **no se afirma su
contenido**. Consideraciones verificables: (a) el contrato mide 41,366 m² por 1,308 ml de colector (31.6 m por metro de
colector), así que es posible que el recarpeteo solo cubra parte del tramo o carriles concretos (fresado de carriles de
rodamiento, sin acotamientos/guarniciones ni cruces); (b) es cantidad licitada, no finiquito; (c) imagen 2010 vs obra
2018–2020 (la sección pudo cambiar). Ninguna de las tres puede confirmarse con datos digitales disponibles.

## 3. Errores generales del motor (51 vías v7, `colosio_componentes_51.csv`)
Total v7 4,310,048 m²; calzada nominal OSM 3,345,138 m²; asfalto v7 / nominal = 1.29 (por vía: mediana 1.49, rango 0.63–2.14).
| Componente | m² (51 vías) | % del asfalto | ¿Error del motor? |
|---|---|---|---|
| Asfalto fuera de la calzada nominal OSM (+1 m) | 1,301,303 | 30.2 % | No: el ancho OSM por carriles (3.1 m) es un supuesto; en Colosio el pavimento visible lo supera |
| Dentro de huella de bocacalles (ancho nominal por clase) | 394,969 | 9.2 % | Ambiguo: es pavimento real de la calzada; incluirlo depende de la definición (recarpeteo suele cubrirlo en la misma pasada, no verificado) |
| De ello fuera de la calzada nominal | 144,028 | 3.3 % | Posible sobreconteo menor (ensanches en esquina/giros) |
| Accesos/estacionamientos (`service` driveway/parking_aisle) | 1,139 | 0.03 % | No: no se cuentan |
| Camellón | no sumado | — | No: se excluye (huecos entre calzadas) |
| Doble conteo de cruces | 0 | — | No: la geometría es una unión; `compartida_m2` = 0 en Colosio |

**Conclusión**: no hay un error general atribuible a camellón, accesos o cruces. No se implementa ninguna corrección:
ningún bug claro y pequeño explica los ≈ 12,000 m². Las causas probables, en orden de plausibilidad y NO cuantificables
con una sola referencia: (1) diferencia de definición del contrato (carriles tratados, sin acotamientos/cruces; el tramo
con colector de 1,308 ml); (2) incertidumbre del tramo: los km de los cruces difieren ≤ 70 m del eje del motor, es decir
hasta ±1,900 m² por extremo (27.6 m/m × 70 m); (3) cambio de sección 2010→2018.

## 4. Siguiente paso propuesto (sin implementar)
Evitar calibrar con n=1. Para decidir si el ancho de 13.8 m por calzada es sobreestimación necesitamos más contratos
con m² y tramo (ver `referencia-licitaciones.md`, solo 1 usable) o una referencia independiente de ancho de calzada
(p. ej. cartografía INEGI vectorial de eje/ancho de vialidad, si existe y es libre). Posible mejora general de bajo
riesgo: reportar por separado `m2_en_bocacalles` en el JSON (9.2 % del asfalto en las 51 vías) para que el usuario
vea el rango con/sin cruces.
