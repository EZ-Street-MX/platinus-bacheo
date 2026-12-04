# Alineación lateral del eje OSM por tramo (#136, A5) — 2026-12-02

Código: `platinus/coreg_eje.py` (API y `COREG_EJE_ACTIVO` intactos), pruebas `tests/test_coreg_eje.py` (11, sintéticas).
Sin verdad de campo: lo medido es **coherencia y robustez**, no exactitud del m². INEGI 2010, 1 m/px.

## Diagnóstico: por qué `coreg_eje` fallaba
1. **Criterio de candidato no discriminante.** La máscara por color (poco saturado, no verde, lado oscuro) marca ~43 % de una
   ventana de ciudad; la fracción de candidato en una banda de 8 m es 0.7-1.0 en *cualquier* t. Sin pico único ni ganancia
   sobre t=0 → "no fiable" (47/53 tramos en ajuste, 83/89 en evaluación). "sin pavimento candidato" sale cuando < 500 px pasan el filtro.
2. **Búsqueda ±8 m** no alcanza desfases de 9-11 m (Solidaridad recorte 2010).
3. **Calzadas separadas:** `prior ∩ buffer 40 m` arrastraba las dos calzadas con un solo desplazamiento.
4. `ajustar_tramos` (vision_fundacional) sí ve el desfase (|k| mediana ~9 m en Solidaridad) pero: franja fija de 5 m (mal en vías
   anchas), signo del eigenvector arbitrario por tramo (k de ±) y sin criterio de continuidad. Útil como idea, no como API.

## Método nuevo (mejora de `coreg_eje`, no duplicado)
- Tramos de 150 m; perfil transversal ±(15+semiancho+5) m: mediana a lo largo del tramo de `luminancia + 4·croma`
  (asfalto = oscuro y poco cromático; vegetación ExG>0.08 = claro). Otsu sobre el perfil: sin dos grupos (>=12 niveles) → **sin evidencia**.
- Cobertura de la banda del prior (ancho real del prior) por el grupo pavimento para t en ±15 m. Si el prior ya cae en pavimento
  (cobertura >= 0.8, mejora < 0.15) → "cero" (no se mueve; no castiga vías más anchas que el prior). Si no, centro de la meseta de t equivalentes.
- Rechazos (el tramo no se mueve y queda el motivo): `sin contraste`, `ambiguo` (varias mesetas), `borde de búsqueda`
  (pico a >= 14.5 m), `atípico` (salta > 6 m respecto a dos vecinos que coinciden), `sin respaldo` (|t| >= 8 m exige un vecino
  movido en el mismo sentido ±6 m).
- Cada eje OSM tiene su región (mitad de la distancia a los otros ejes): las dos calzadas con camellón se alinean por separado.
  No se implementó "dos mínimos del perfil" para vías con un solo eje y camellón.
- Salida del prior: solo parte poligonal y rejilla de 1 cm (los saltos entre tramos dejaban astillas que rompían `geo.a_geojson`).
  Se tocó `platinus/geo.py` (a_geojson tolera geometrías degeneradas); no se tocó `contexto.py` ni `medicion.py`.

## Resultados (v. nuevo vs. anterior)
**Banco común** (ventanas 400 m; prior eje OSM ±4 m; ventanas `ajuste` para calibrar; `evaluacion` solo reportada,
aunque vi sus conteos al comparar dos pesos de croma: la elección se apoyó en bench_vision/ajuste):
| partición | tramos | anterior movidos / no fiable | nuevo "cero" (ya alineado) | movidos | sin evidencia* |
|---|---|---|---|---|---|
| ajuste | 106 | 6 / 47 de 53 | 69 % | 4 (|t| med 4 m) | 28 % |
| evaluación | 146 | 6 / 83 de 89 | 63 % | 1 | 36 % |
(*sin contraste + ambiguo + borde + sin respaldo). Falsos positivos sobre huellas de edificios (OSM erosionadas 1.5 m): **0 m² de
cambio** antes/después en las 48 ventanas (el prior corrido no entra a edificios; con 4 m de banda y pocos tramos movidos la prueba es poco sensible).
Los desfases reales son raros en el banco: la mayoría de tramos ya cae en pavimento.

**Recortes `bench_vision`** (donde se halló el problema): Solidaridad nuevo = 7-11 m en 5/6 tramos (el anterior: 0 movidos); a ojo la
banda corrida cae sobre la calzada y la original queda ~7 m al lado. Quiroga y Fco. Serna (vía ausente en 2010): **sin contraste** en
todos los tramos (correcto: no se inventa un desfase). Periférico Sur: cero/ambiguo.

**Desfase inyectado** (se corre el eje d = ±6, ±10 m en tramos 'cero' con pavimento <= 14 m; éxito = |t+d| <= 2 m):
ajuste (n=18 por d): recupera 50-67 %, mueve mal 0-17 %, resto incierto/no mueve. **Evaluación (n=12): recupera 17-33 %, "mueve mal"
25-58 %** (parte son equivalencias legítimas dentro de pavimento más ancho que la banda, no distinguibles aquí). No es robusto
fuera del ajuste: se trata como hallazgo parcial.

**`python -m platinus.unificada`** (4 vías; sin coreg = anterior, que no movía nada en estas vías):
| vía | tramos | cero | movido | incierto | neta asfalto m² (antes → ahora) |
|---|---|---|---|---|---|
| Boulevard Solidaridad | 258 | 56 % | 17 % (t 4-14 m) | 27 % | 737 118 → 723 751 (-1.8 %) |
| Calle Navarrete | 75 | 64 % | 7 % (-12..-14 m: 3; 7-8 m: 2) | 29 % | 148 278 → 162 343 (+9.5 %) |
| Periférico Sur | 26 | 66 % | 4 % | 31 % | 48 139 → 48 126 |
| Boulevard Morelos | 82 | 65 % | 8 % (5-10 m) | 28 % | 250 320 → 250 424 |
Total neto 1 183 856 → 1 184 643 m² (+0.07 %); "medido" y "incierto" casi iguales (1 179 988 / 119 635 vs 1 179 535 / 119 182).
El cambio por vía es de +-2 a 10 %, **sin referencia para saber su signo**; no se afirma mejora de exactitud.
QA visual: `qa_visual.py "Calle Navarrete"` (contorno medido sobre calzada en los tramos corridos, sin desborde al lote) y recorte
Solidaridad (prior original vs. corrido).

## Lecciones y límites
- **Polaridad**: con luminancia sola, en Navarrete el suelo es más oscuro que la calzada → el pico se iba al lote (-9..-14 m, medido = 0
  tras un fallo de geometría). El croma (suelo más cromático) lo corrige en ese caso y conserva Solidaridad; es heurístico (peso 4 por
  barrido en dos escenas) y no se sabe si generaliza. 3 tramos de Navarrete siguen en -12..-14 m (cerca del límite): revisar.
- Cobertura >= 0.8 con ancho de banda del prior: vías angostas/anchas dependen del `prior` (en el banco ±4 m; en el motor, carriles × ancho supuesto).
- Falló la ventana de 300 m antigua por mezclar calzadas y curvas; tramos de 150 m con traslación recta aproximan curvas (error en curvas cerradas).

## Siguiente paso
1. Mantener `COREG_EJE_ACTIVO=1` (los tramos dudosos no se mueven) pero tratar lo recuperado por desfase >= 10 % del ancho como
   incierto (ya existe `CTX_COREG_FRAC_ANCHO` en medicion.py; depende de A3).
2. Referencia independiente de ancho de calzada (m² de licitaciones, #117) para medir el signo del efecto en Solidaridad/Navarrete.
3. Vías con un solo eje y camellón: dos mínimos del perfil (pendiente).
