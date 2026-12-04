# Diagnóstico de la superficie incierta (issue #134)

Sin verdad de campo: las causas son **hipótesis diagnósticas** del motor (banderas internas + estadística de píxeles),
no mediciones ni precisión. El diagnóstico no cambia m² (verificado: medido/inferido/incierto idénticos antes/después en
4 vías al instrumentar; ver «Nota de verificación»).

## Qué se implementó
- `platinus/diagnostico.py`: reparte el incierto final en trozos disjuntos (suman exactamente el incierto) con
  `causa`, `detalle`, `senal` (señal de raster), `metodos`, `acuerdo` (reservado, `null`), `confianza` (0–1, heurística).
- Instrumentación mínima: `contexto.reconstruir` devuelve `incierto_causas`; `_extender_cota` y `_borde_lado` exponen el
  motivo por estación (`motivos`, `motivo`); `medicion` lo propaga; `unificada` añade historia (`tramos_sin_evidencia`)
  y OSM no confirmado.
- Salida: `geometrias_categorias.incierto` es un `FeatureCollection` (contrato `docs/contrato-diagnostico.md`) y
  `incierto_causas_m2` por vía. `geo.geometria_plana` permite a KML/QA/banco leerlo como geometría.
- `scripts/linea_base.py` (CSV por vía; `--ablar <componente>`), `scripts/recorte_causas.py` (recorte QA 800 px).
- Slugs ASCII: `error_geometrico`, `baja_resolucion`, `vegetacion`, `vehiculo`, `cambio_historico`, `sin_informacion`.

## Línea base (`docs/evaluacion/linea_base.csv`, INEGI 2010, 11 vías, cobertura 100 %)
Incierto m² / medido m² (%): Quiroga 171,708 / 381,970 · Lázaro Cárdenas 87,239 / 246,151 · Río Sonora N 83,938 / 164,158 ·
Solidaridad 81,229 / 736,099 · Serna 76,467 / 116,176 · Monteverde 63,884 / 115,004 · Luis Encinas 25,030 · Navarrete 19,001 ·
Colosio 18,774 · Morelos 15,772 · Periférico Sur 3,181. Tiempo 9 s – 4 min por vía (CPU compartida).
Ojo: «Periférico Sur», «Monteverde» y «Río Sonora» se resolvieron a nombres OSM sin prefijo (ver CSV).

## Causas (`docs/evaluacion/incertidumbre_causas.csv`, 11 vías; detalle fino en 4 vías: Periférico, Morelos, Navarrete, Serna)
| Causa | Detalle | m² (4 vías) | Lectura |
|---|---|---|---|
| cambio_historico | vía no visible en imagen 2010 (existencia) | 52,376 | obra posterior o monte; en Quiroga 100 k m² (59 %) |
| fallo_algoritmo | interrupción: tramo > GAP_MAX_M (40 m) | 28,345 | no se interpola el borde |
| fallo_algoritmo | cota saturada: asfalto sigue más allá de la cota extendida | 10,019 | calzada real más ancha que OSM+margen, o pavimento ajeno |
| fallo_algoritmo | cota saturada: supera techo p90 de la vía | 6,259 | |
| fallo_algoritmo | interrupción: salto de ancho | 4,936 | |
| error_geometrico | cota saturada cerca de cruce / otra calzada / fuera de dominio | 3,812 | topología impide extender |
| baja_resolucion / falta_contraste / confusion_material | residual por raster | 2,597 / 2,287 / 561 | trozos < 2 px de ancho o pavimento sin contraste |
| sombra, vegetacion, vehiculo | residual por raster; cota con sonda oscura | 101 + 75 + 59 | **casi nada**: las sombras ya se infieren |
En las 11 vías (corrida previa al desglose): `fallo_algoritmo` ≈ 63 % del incierto, `cambio_historico` ≈ 28 %, resto < 9 %.

**Hallazgo clave:** sombras/vehículos/vegetación NO son la fuente de incertidumbre actual (<0.5 %). El incierto es
principalmente (a) algoritmo (cota/interrupción) y (b) imagen de 2010 vs. vía actual. El recorte QA de Navarrete mostró
además asfalto «medido» (rojo) sobre suelo desnudo donde la vía no existía en 2010: es el riesgo de falso positivo que
reporta el banco común (≈25 % de m² de techos clasificados como asfalto); **no** está en el incierto y no se corrige aquí.

## Ablación (`docs/evaluacion/ablacion.csv`; 7 vías: Periférico, Morelos, Monteverde, Navarrete, Serna, Río Sonora N, Encinas)
Δ respecto a la línea base (suma de 7 vías; incierto base ≈ 270 k m²).
| Componente apagado | Δmedido | Δinferido | Δincierto | Δtiempo |
|---|---|---|---|---|
| cota adaptativa | −269,374 | −3,745 | **+286,319 (+99.7 %)** | +27 s |
| coreg_eje | −3,445 | −56 | +9,591 (+3.3 %) | +48 s |
| corte por gap 40 m | 0 | +3,125 | −3,176 | +27 s |
| corte por salto de ancho | 0 | +3,134 | −3,130 | +41 s |
| corte por topología | 0 | +44 | −42 | −15 s |
| existencia (vision_existencia) | +16,546 | +1,371 | −20,175 | +39 s |
| tramos sin evidencia | +17,616 | +2,275 | −35,759 | +23 s |
Lectura: la cota adaptativa es esencial (sin ella el incierto se duplica). Apagar existencia/tramos sin evidencia
«reduce» incierto pero convirtiéndolo en medido sobre tramos no visibles: es medición falsa, no se propone.
Los cortes por gap/salto/topología explican poco (≈3 k m²): la interrupción grande es «tramo largo» sin
asfalto fiable a ambos lados, no el límite de 40 m. Tiempos con ruido (CPU compartida).

## Correcciones
Ninguna cambia el motor en esta entrega: las candidatas aumentan el riesgo de inferir sin evidencia y no hay
verdad de campo; probarlas contra FP de `scripts/banco_comun.py` (huellas de edificios) antes de activarlas.

## Propuesta por causa (A4 sombras / A5 geometría)
- **fallo_algoritmo / cota saturada (más allá de ext)**: ampliar `CTX_COTA_MAX_M` solo con terminador no-vial claro y
  contraste borde ≥ umbral; si el asfalto continúa > ext, clasificar como calzada ancha vs. pavimento ajeno con la
  clase `pavimento_contiguo` y la identidad de calzada (A5). Meta: bajar ~16 k m² (4 vías) sin ampliar medido a ciegas.
- **fallo_algoritmo / interrupción tramo largo**: interpolar con apoyo unilateral solo si el ancho del lado fiable
  es coherente con la mediana de la vía y hay continuidad de eje (A5); si no, mantener incierto.
- **error_geometrico (cruces/solapes)**: modelar el cruce como nodo (polígono de intersección) en vez de cortar; A5.
- **sombra (A4)**: hoy casi no hay incierto por sombra; la tarea es evitar falsos «medidos» en sombra y verificar
  inferencias de sombra con una segunda fecha (multitemporal) o el modelo OSS, no reducir incierto.
- **vehiculo/vegetacion**: residuales; validar con el segmentador OSS y dejar incierto si hay desacuerdo.
- **baja_resolucion**: trozos < 2 px: declarar incierto por diseño (límite de INEGI 1 m), no «resolver».
- **cambio_historico**: requiere imagen posterior (#118 posteriores a 2010) o fotos 2023+ (Mapillary); sin ello es incierto legítimo.
- **Falso positivo del medido**: añadir al diagnóstico una prueba de «asfalto sobre no-pavimento» (suelo/techos) con el banco común.

## Nota de verificación
Antes de fusionar la rama principal, los m² con el motor instrumentado coincidieron a 0.01 m² en 4 vías
(Periférico, Morelos, Navarrete, Serna). Tras fusionar la rama principal, Periférico Sur da medido 47,954 / incierto 3,196 tanto con como sin esta
instrumentación (verificado en un worktree de la rama principal): el cambio viene de otros agentes, no del diagnóstico.
No se ejecutó resolución específica por causa (alcance reducido por el coordinador). Pendiente: rerun de la
línea base con el desglose fino en las 11 vías.
