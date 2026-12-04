# Validación con catálogos de licitación municipales (2017-2022) — 2026-12-04

## 0. Partición AJUSTE/PRUEBA (congelada ANTES de calcular cualquier error)
Unidad = vía (no tramo). Universo primario = vías con catálogo municipal de recarpeteo/riego sobre pavimento existente
y m² por tramo de-a: Colosio (2018, contrato CompraNet 1938233), García Morales, Quiroga, Gaxiola, Gastón Madrid,
Quijada, Reforma (7 vías). Mazatán (pavimentación nueva 2019, posterior a la imagen 2010) y Juárez (solo riego de
liga; equivalencia de nombre no confirmada) quedan fuera de la partición como SENSIBILIDAD (no entran al ajuste ni a
la prueba). Filas de prensa: excluidas.
Regla: Colosio fijo en PRUEBA; las otras 6 vías ordenadas alfabéticamente y barajadas con `random.Random(20261204)`;
las 3 primeras = AJUSTE, las 3 últimas = PRUEBA.
- AJUSTE (3 vías): Calle Gastón Madrid, Calle Quijada (2 tramos), Boulevard Quiroga.
- PRUEBA (4 vías): Blvd. Colosio, Boulevard García Morales (2 cuerpos), Calle Leandro P. Gaxiola, Calle Reforma.
Esta partición no se cambia tras ver errores (se reproduce en `scripts/validacion_licitaciones.py::particion`).

Reproducir: `nice python -m scripts.validacion_licitaciones [--etapa recorte|ajuste|prueba]` → `docs/evaluacion/validacion_licitaciones.csv`
(un renglón por fila de referencia × versión v5/v8/v9x). Referencias: `docs/evaluacion/referencias_m2.csv` (se añadió la columna
`uso_validacion`: las 3 filas de prensa = `excluida_prensa`, no se calculan).

## 1. Método de corte
Polígono = medido+inferido (`geometrias_categorias`). Calle principal = ways OSM del índice con el nombre de la vía encadenados al
corredor del motor. Cruces = ways OSM con el nombre de-a (<= 15 m de la calle; si no hay, el más cercano <= 300 m, bandera
`cruce_aproximado`). Corte = región entre dos rectas perpendiculares a la calle en cada cruce, a <= 90 m de la calle (<= 54 m por
cuerpo). Cuerpo norte/sur/oriente: sentido OSM por vía exclusiva de un sentido y reparto Voronoi entre calzadas. Bocacalles: huella de
transversales OSM por clase (ancho nominal 5-12 m, como `componentes_vias.py`); "sin bocacalles" = tramo − huella. Evaluable = el corredor
del motor cubre >= 90 % de la calle entre los cruces. Longitud = distancia en línea recta entre cruces (solo orientativa).

## 2. Resultados v8 (medido+inferido; error = (motor − referencia) / referencia)
| Vía | Tramo | Cuerpo | Grupo | Ref m² | Long m | v8 m² | Boc. m² | Err % | Err sin boc % | Err con incierto % | Nota |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Colosio 2018 | Solidaridad–Quintero Arce | ambos | PRUEBA | 41,366 | 1,945 | 53,165 | 4,364 | +28.5 | +18.0 | +32.9 | |
| García Morales | Solidaridad–Quiroga | norte | PRUEBA | 53,042 | 2,694 | 27,566 | 3,468 | −48.0 | −54.6 | −6.6 | cruce Solidaridad a 233 m del corredor |
| García Morales | Solidaridad–Quiroga | sur | PRUEBA | 48,961 | 2,695 | 30,365 | 2,566 | −38.0 | −43.2 | +7.0 | ídem |
| Reforma | Serna–Solidaridad | ambos | PRUEBA | 13,513 | 935 | 26,627 | 2,730 | +97.1 | +76.9 | +154.8 | |
| Gaxiola | Periférico N.–Campeche | ambos | PRUEBA | 19,836 | — | — | — | — | — | — | cruces a 1.3 y 2.9 km del corredor del motor: sin cobertura |
| Quiroga 2021 | Navojoa–Gaspar Luken | oriente | AJUSTE | 9,850 | 498 | 3,378 | 285 | −65.7 | −68.6 | −3.1 | casi todo clasificado incierto |
| Quijada (2 tramos) | Solidaridad–L. del Castillo–Reforma | ambos | AJUSTE | 14,280 / 15,912 | ~1,050 / ~1,170 | 0 | — | n/a | n/a | n/a | tramos fuera del corredor v8 (termina en Solidaridad): no evaluable |
| Gastón Madrid | Revolución–Ign. López Rayón | ambos | AJUSTE | 2,634 | — | — | — | — | — | — | "López Rayón" no existe en el índice OSM |
| Mazatán, Juárez | — | — | SENSIBILIDAD | 4,352 / 14,000 | — | — | — | — | — | — | cruces fuera del corredor / nombre ausente |

Cobertura real: de 11 filas municipales (10 nuevas + Colosio), **5 son evaluables** (Colosio, GM norte, GM sur, Reforma, Quiroga; 4 vías).
Para v5 y v9x el patrón es el mismo (v9x ≈ v8 ± 2 puntos; v5 sobreestima más: Colosio +37.2, Reforma +163.3, GM −12.6; ver CSV).

## 3. AJUSTE: sesgo de v8
Solo **1 vía evaluable** en AJUSTE (Quiroga oriente): v8 −65.7 % (−68.6 % sin bocacalles). Quijada (corredor no cubre los tramos) y
Gastón Madrid (cruce inexistente en OSM) quedan fuera por cobertura/identificación, no por el error. Con n=1 **no puede declararse sesgo
consistente**, y el único sesgo es negativo (el motor mide de menos; restar bocacalles lo empeoraría). **No se propone ni se evalúa
ninguna corrección** (ni sustracción de bocacalles ni desplazamiento de borde): sería ajustar a un dato. La partición no se alteró.

## 4. PRUEBA: error base de v8, sin corrección (n = 3 vías evaluables: Colosio, García Morales, Reforma; Gaxiola sin cobertura)
Error por vía (pooled si hay 2 cuerpos): Reforma +97.1 %, García Morales −43.2 % (−49.1 % sin boc.), Colosio +28.5 % (+18.0 % sin boc.).
Media de errores por vía = **+27.5 %**, IC95 bootstrap por vía (20,000 remuestreos, semilla 20261204) **(−43.2 %, +97.1 %)**; error absoluto
medio 56.3 % (IC 28.5–97.1). Sin bocacalles: sesgo +15.2 % (−49.1, +76.9), MAE 48.0 %. v9x: +25.1 % (−44.0, +90.8); v5: +62.6 % (−12.6, +163.3).
Con n=3 el IC es el rango de los datos: **no hay sustento estadístico para ninguna cifra de precisión, y mucho menos «< 5 %»**. Lo único
afirmable: el error por vía es de decenas de puntos porcentuales y de signo variable (Reforma/Colosio sobre; García Morales/Quiroga bajo).
Exploratorio (no preregistrado): medido+inferido+incierto da −0.1 % (v8) en García Morales y −3.1 % en Quiroga, pero sobreestima Colosio
(+32.9 %) y Reforma (+154.8 %): el "incierto" parece contener pavimento real donde subestima y exceso donde sobreestima; no usar como corrección.

## 5. Advertencias sobre las referencias
- Las cantidades de catálogo de conceptos son **proyecto contratado (cantidad licitada), no área medida ni finiquito**.
- El recarpeteo puede no cubrir toda la calzada (carriles tratados, sin cruces/acotamientos/camellones): GM da 19.7 m de ancho equivalente
  por cuerpo y Reforma 14.5 m para ambos sentidos; dependen de qué cubre el concepto, no solo del motor.
- «Riego» (de liga) y «fresado»/«trazo» se miden aparte y **no son una segunda capa**; en varios catálogos riego = trazo = recarpeteo (mismo m²),
  por eso se usa una sola cifra por tramo. Juárez (solo riego, nombre no confirmado) y Mazatán (obra nueva 2019 vs imagen 2010) = sensibilidad.
- Imagen del motor 2010 vs obras 2017-2022: la sección pudo cambiar. Las 3 filas de prensa (secundarias, conflictivas) se excluyen.
- Cruces aproximados (GM, 233 m) o tramos fuera del corredor limitan las filas utilizables; ampliar la cobertura exige correr el motor
  sobre los tramos exactos (no se hizo: no se cambia el motor).
