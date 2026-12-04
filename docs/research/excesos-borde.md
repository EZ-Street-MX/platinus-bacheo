# Diagnóstico de los excesos de borde de v8 (semiancho − distancia al objeto Mapillary > 3 m)

Fecha: 2026-12-03 · Scripts: `scripts/excesos_borde.py` (rasgos), `scripts/excesos_recortes.py` (hojas de contacto, fuera de git) ·
Datos: `docs/evaluacion/excesos_borde.csv`. **No se ajusta ningún umbral del motor contra Mapillary** (`DECISIONS.md`); Mapillary solo
localiza los casos. Resultado: **diagnóstico sin cambio de motor; no se produjo v9** (ver «Regla de camellón»).

## Casos
- 909 tramos-lado (50 m) con objeto 2023+ y exceso > 3 m en v8 (el CSV de `mapillary_features` da 886 porque exigía además polígono
  v5; aquí solo v8). Exceso mediano 5.5 m (P25 4.0, P75 8.9, máx 26). Concentrados en Colosio 126, Camino del Seri 120, Reyes 94, Reforma 79,
  Navarrete 76, Piña 65.
- Rasgos por caso (franja entre objeto y borde v8): fracción medida/inferida/estimada/excluida/incierta, causa de incierto, expansión
  2010→2017 y 2017→2025, distancia al cruce nombrado más cercano, filas de objetos de ambos lados, huellas.
- Hallazgos de rasgos: la franja es 80 % «medido» por mediana y 0 % «estimado» (no es el prior: es lo que el segmentador vio en la
  ortofoto 2010); solo 21 % de los casos tiene > 20 % de la franja en incierto (causa dominante `fallo_algoritmo`); el límite MDS
  (`limite_fisico_mds`) aparece en 46 casos: no explica el exceso (v8 ya lo aplica).
- **Obra posterior a 2010**: solo 23 casos (2.5 %) tocan la zona de expansión 2010→2025 (que mide manchas urbanas nuevas, no
  angostamientos), 0 en la muestra visual. La ortofoto 2010 no puede mostrar obras posteriores; no es identificable con estas fuentes
  y no se afirma ni se descarta.
- Huellas: la cobertura de edificios es insuficiente para usarlas como rasgo (mediana «sin huella a 15 m del borde»); descartado.

## Muestra visual (63 casos, estratificada por exceso 3–5/5–8/>8 m × ancho <15/15–25/>25 m, semilla 7)
Recortes de 90 × 90 m de la ortofoto INEGI 2010 (2 px/m, 11 hojas) con eje, borde v8, tope y objeto superpuestos; un solo
observador (yo), juicio visual, subjetivo. Clase por caso en la columna `clase_visual` del CSV.

| Clase (visual) | n | % [IC95 Wilson] | exceso mediano m |
|---|---|---|---|
| Frontal / lote / terracería / estacionamiento pegado a la calzada (el borde v8 pasa a suelo claro tras el borde real) | 32 | 51 [39; 63] | 6.1 |
| Bocacalle o cruce amplio | 12 | 19 [11; 30] | 7.2 |
| Camellón / objeto dentro de la calzada (postes en camellón) | 10 | 16 [9; 27] | 5.6 |
| Eje OSM desplazado de la calzada 2010 (semiancho otro lado ≈ 0; todo Camino del Seri) u obra | 7 | 11 [5; 21] | 9.9 |
| Indeterminado (geolocalización u obra) | 2 | 3 | 3.3 |

Lectura: más de la mitad es medición que se extiende a lotes/terracería/frentes contiguos a la calzada (error del segmentador por
contraste débil, no de geometría); el resto es mezcla de cruces (el ancho medido incluye radios de esquina, el poste está en la
banqueta), camellones con postes y ejes mal alineados. No se detectó error de geolocalización claro: queda dentro de «indeterminado»,
cota inferior. Un poste retranqueado tras banqueta no refuta asfalto, por lo que parte de «bocacalle» y «frontal» puede ser asfalto real.

## Reglas físicas probadas (independientes de Mapillary salvo la posición de objetos)
Evaluadas en los 909 casos y contra las 63 etiquetas visuales (aciertos por clase):

| Regla | casos (909) | camellón (10) | frontal (32) | bocacalle (12) | eje (7) |
|---|---|---|---|---|---|
| Filas de objetos a ambos lados del eje (suma ≥ 5 m), franja central 60 % medida como asfalto y exceso en ambos lados | 221 (24 %) | 3 | 7 | 5 | 0 |
| Semiancho del otro lado < 2 m (polígono pegado al eje por un solo lado) | 152 (17 %) | 1 | 5 | 1 | 4 |
| Cruce nombrado a ≤ 30 m del centro del tramo | 567 (62 %) | 6 | 21 | 10 | 2 |
| Zona de expansión 2010→2025 | 23 (2.5 %) | 0 | 0 | 0 | 0 |

## Regla de camellón (v9): rechazada
La regla propuesta («dos filas de postes flanquean el eje y el motor mide la franja central como asfalto → camellón») acierta
3/15 (precisión 20 %) con recall 30 % sobre camellones visuales: una calle estrecha con postes en ambas banquetas y medición extendida a
frentes cumple lo mismo. Con esa precisión, restar la franja central quitaría asfalto real en 4 de cada 5 casos, así que **no se implementó
v9, ni prueba unitaria, ni carpeta v9** (no hay clase sistemática con regla física separable). Tampoco la asimetría (precisión 4/15 para eje desplazado)
ni la cercanía de cruce (62 % de los casos: no discrimina).

## Siguiente paso sugerido (no hecho)
La clase dominante (frontal/lote, ~51 %) pide una señal propia del segmentador (textura/contraste de suelo claro frente a asfalto en la
ortofoto 2010, o consistencia con la banqueta), evaluada con referencia independiente y no con Mapillary. Un etiquetado visual más amplio
(un solo observador aquí) o una revisión `agente:chatgpt` de las 63 hojas daría IC más estrechos. Limitaciones: etiquetas de un solo
observador, ortofoto 2010 frente a objetos 2023+, huellas de cobertura parcial, 886 vs 909 casos por el pareo con v5.
