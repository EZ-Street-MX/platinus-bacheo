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
| Gaxiola | Periférico N.–Campeche | ambos | PRUEBA | 19,836 | 1,682 | 22,586 | 2,564 | +13.9 | +0.9 | +36.9 | vía OSM «Leonardo P Gaxiola» (§6) |
| Quiroga 2021 | Navojoa–Gaspar Luken | oriente | AJUSTE | 9,850 | 498 | 3,378 | 285 | −65.7 | −68.6 | −3.1 | casi todo clasificado incierto |
| Quijada 1 | Solidaridad–L. del Castillo | ambos | AJUSTE | 14,280 | 1,049 | 13,978 | 1,024 | −2.1 | −9.3 | +15.9 | cruce Solidaridad con 2 calzadas (se toma la más cercana) |
| Quijada 2 | L. del Castillo–Reforma | ambos | AJUSTE | 15,912 | 1,174 | 14,419 | 1,169 | −9.4 | −16.7 | +23.8 | |
| Gastón Madrid | Revolución–Ign. López Rayón | ambos | AJUSTE | 2,634 | 207 | 2,429 | 373 | −7.8 | −22.0 | +22.2 | «López Rayón» = OSM «Rayon» (alias, §6) |
| Mazatán | Solidaridad–Gaxiola | ambos | SENSIBILIDAD | 4,352 | — | — | — | — | — | — | no evaluable: sin cruce Solidaridad en el corredor OSM (§6) |
| Juárez | Periférico N.–Calle 7 | ambos | SENSIBILIDAD | 14,000 | — | — | — | — | — | — | no evaluable: «Calle 7» no existe sobre la Juárez que cruza Periférico (§6) |

Cobertura real tras la ampliación (§6): de 11 filas municipales (Quijada = 2 tramos), **9 son evaluables**
(Colosio, GM norte/sur, Reforma, Gaxiola, Quiroga, Quijada ×2, Gastón Madrid; 7 vías); no evaluables: Mazatán y Juárez (sensibilidad).
Quijada y Gaxiola solo existen para v8 (la ampliación no se corrió para v5/v9x). Patrón en el resto: v9x ≈ v8 ± 2 puntos;
v5 sobreestima más (Colosio +37.2, Reforma +163.3, GM −12.6; Gastón Madrid v5 +39.0, v9x −8.8).

## 3. AJUSTE: sesgo de v8 (n = 3 vías evaluables: Quijada, Quiroga, Gastón Madrid)
v8 por vía (pooled): Quijada −5.9 % (2 tramos: −2.1, −9.4), Gastón Madrid −7.8 %, Quiroga oriente −65.7 %. Media −26.5 %; sin bocacalles −34.6 %.
Las tres son negativas (el motor mide de menos frente a la cantidad licitada) pero con magnitudes muy distintas (−6 a −66 %): con n=3 y una sola
vía lejana (Quiroga, casi todo clasificado incierto) **no se declara sesgo consistente ni corrección**. Restar bocacalles lo empeoraría.
**No se propone ni se aplica ninguna corrección** (sería ajustar a un dato). La partición no se alteró.

## 4. PRUEBA: error base de v8, sin corrección (n = 4 vías evaluables: Colosio, García Morales, Reforma, Gaxiola)
Error por vía (pooled si hay 2 cuerpos): Reforma +97.1 %, García Morales −43.2 % (−49.1 % sin boc.), Colosio +28.5 % (+18.0 % sin boc.),
Gaxiola +13.9 % (+0.9 % sin boc.). Media de errores por vía = **+24.1 %**, IC95 bootstrap por vía (20,000 remuestreos, semilla 20261204)
**(−25.3 %, +76.3 %)**; error absoluto medio 45.7 % (IC 21.2–79.9). Sin bocacalles: sesgo +11.7 % (−32.3, +57.9), MAE 36.2 %.
v9x (sin Gaxiola): +25.1 % (−44.0, +90.8); v5: +62.6 % (−12.6, +163.3).
Con n=4 el IC sigue siendo casi el rango de los datos: **no hay sustento estadístico para ninguna cifra de precisión, y mucho menos «< 5 %»**.
Lo afirmable: el error por vía va de pocos a decenas de puntos porcentuales y de signo variable (Reforma/Colosio/Gaxiola sobre; García Morales/Quiroga bajo).
Exploratorio (no preregistrado): medido+inferido+incierto da −0.1 % (v8) en García Morales y −3.1 % en Quiroga, pero sobreestima Colosio
(+32.9 %), Reforma (+154.8 %) y Gaxiola (+36.9 %): el «incierto» parece contener pavimento real donde subestima y exceso donde sobreestima; no usar como corrección.

## 5. Advertencias sobre las referencias
- Las cantidades de catálogo de conceptos son **proyecto contratado (cantidad licitada), no área medida ni finiquito**.
- El recarpeteo puede no cubrir toda la calzada (carriles tratados, sin cruces/acotamientos/camellones): GM da 19.7 m de ancho equivalente
  por cuerpo y Reforma 14.5 m para ambos sentidos; dependen de qué cubre el concepto, no solo del motor.
- «Riego» (de liga) y «fresado»/«trazo» se miden aparte y **no son una segunda capa**; en varios catálogos riego = trazo = recarpeteo (mismo m²),
  por eso se usa una sola cifra por tramo. Juárez (solo riego, nombre no confirmado) y Mazatán (obra nueva 2019 vs imagen 2010) = sensibilidad.
- Imagen del motor 2010 vs obras 2017-2022: la sección pudo cambiar. Las 3 filas de prensa (secundarias, conflictivas) se excluyen.
- Cruces aproximados (GM, 233 m) limitan las filas utilizables; Mazatán y Juárez siguen sin ubicarse (§6).


## 6. Ampliación de cobertura sobre los tramos exactos (2026-12-04)
Método: motor del repo (sin tocar umbrales) con `python -m platinus.unificada "<consulta>" --congelado --json data/resultados/v8t/<slug>.json`
sobre la vía OSM que contiene el tramo, y el mismo corte por cruces de §1. Consultas y alias: `CONSULTAS` y `CRUCE_ALIAS` en
`scripts/validacion_licitaciones.py`. Solo v8. Los alias de cruce exigen cruce topológico (no se usa la búsqueda aproximada de 300 m).
- **Quijada**: la vía «Calle Quijada» del motor termina en Solidaridad (OSM «Enrique Quijada», oeste); al oriente OSM la llama «Avenida Enrique Quijada»
  (ways 28824547, 28824545). Cruces López del Castillo (way 29771470) y De la Reforma (way 83987708) topológicos. Cobertura 100 %.
- **Gaxiola**: el corredor «Leandro P. Gaxiola» queda al norte de Periférico Norte (cruces a 1.3–2.9 km); OSM rotula el tramo sur «Leonardo P Gaxiola»
  (way 29771925, probable error de nombre), que cruza topológicamente Periférico Norte (way 83811693) y Campeche. Alias de cruce «Campeche» = nombre exacto
  (excluye «Callejón Campeche»). La identidad se apoya en nombre casi igual y en cruzar ambos cruces del tramo; confianza media.
- **Gastón Madrid**: «Ignacio López Rayón» → OSM «Rayon» (way 28703104), la única que cruza Gastón Madrid (la otra «Rayon» está a 497 m y no cruza).
  Ancho equivalente 2,634 m² / 207 m ≈ 12.7 m, coherente con calle local. Confianza media (equivalencia de nombre por única coincidencia topológica).
- **Mazatán** (no evaluable): el único way OSM «Avenida Mazatán» (29966735) no toca Solidaridad (a 733 m) ni Gaxiola (a 306 m); no se extrapola.
  Además es obra nueva 2019 vs imagen 2010.
- **Juárez** (no evaluable): el corredor «Benito Juárez» que cruza Periférico Norte no tiene «Calle 7»; la única «Calle 7» cercana por nombre está en otra colonia
  (≈4 km al oeste). La equivalencia con «Calle Juárez» sigue sin confirmar; no se ubica por conjetura.
- Advertencias vigentes (§5): cantidades contratadas (no área medida), recarpeteo posiblemente parcial (Quijada/Gaxiola dan 12–13 m de ancho equivalente:
  calzada completa es plausible, no verificado), imagen 2010 vs obra 2017-2022. Quijada 1: Solidaridad tiene dos calzadas; el corte toma el par de cruces más
  corto (`cruce_multiple`), por lo que el inicio del tramo puede variar algunas decenas de metros.
