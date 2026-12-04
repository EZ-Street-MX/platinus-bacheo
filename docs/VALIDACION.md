# Validación de mediciones

Sin mediciones de referencia **no se reporta precisión**. Este archivo registra comparaciones reales.

## Protocolo 1 — Ancho de calzada en Solidaridad (Google Earth, regla)
En cada punto medir el **ancho de asfalto de la calzada sentido sur→norte (A→B)**, de guarnición a guarnición
(sin camellón ni banqueta), perpendicular al eje. Anotar fecha de la imagen de Google Earth.

| km | Punto (lat, lon) | Carriles OSM | Ancho modelo (m) | Ancho medido (m) | Fecha imagen |
|---|---|---|---|---|---|
| 0.0 | 29.037776, -110.958533 | 2 | 6.2 |  |  |
| 2.2 | 29.057271, -110.965306 | 4 | 12.4 |  |  |
| 4.3 | 29.073733, -110.976552 | 4 | 12.4 |  |  |
| 6.2 | 29.089297, -110.989659 | 4 | 12.4 |  |  |
| 8.5 | 29.109598, -110.992321 | 5 | 15.5 |  |  |
| 10.7 | 29.130812, -110.992629 | 5 | 15.5 |  |  |
| 13.0 | 29.149592, -110.996524 | 5 | 15.5 |  |  |
| 15.1 | 29.170393, -110.998551 | 5 | 15.5 |  |  |

Herramienta: `python3 -m platinus.validacion anchos docs/VALIDACION.md` y `python3 -m platinus.validacion areas medido.geojson referencia.geojson` (IoU, error de área, intervalo bootstrap con n ≥ 5).
Uso: con ≥ 8 mediciones se calibra el ancho de carril efectivo (`config.py`) y se calcula el error del modelo por punto.
Opcional de alto valor: área medida a mano de 1–2 tramos completos de ~500 m (polígono en Google Earth) para comparar m².

## Protocolo 2 — Muestra GE01–GE30 (Google Earth Pro, regla, computer use)
Puntos: `docs/evaluacion/ge_puntos.kml` (aleatorio estratificado, partición AJUSTE/PRUEBA congelada). Mide Claude con
computer use según `.claude/skills/medir-google-earth/SKILL.md` (excepción a AGENTS.md 5): **solo la calzada que contiene
el marcador**, perpendicular, de guarnición a guarnición, sin camellón, banqueta ni concreto; fecha de imagen; dudosos
marcados y puntos no medibles vacíos con motivo. Captura ciega en `ge_captura.csv`; comparación: `python scripts/evaluar_ge.py`.

## Protocolo 3 — Áreas por tramo GT (Google Earth Pro, polígono de la regla, computer use)
Un tramo aleatorio de 250 m por vía con resultado v8 (`scripts/tramos_google_earth.py`, partición por vía congelada).
Claude traza el asfalto de todas las calzadas entre los cortes del KML (skill `medir-google-earth`); compara
`python scripts/evaluar_ge.py --tramos` contra `area_v8_m2`. Es la referencia de m² independiente que pide AGENTS.md 3.

## Resultados
(pendiente)

## Prueba real 1 — Periférico Sur sobre ortofoto OpenAerialMap (2026-12-01)
- Imagen: OAM `5e223b4e50259f000541fc3c` ("akiwik,i", tirogue), **CC BY 4.0**, 2020-01-17, GSD terreno 0.065 m
  (EPSG:3857 0.0746). Huella ≈ 0.6 × 0.5 km; cubre ~600 m del Periférico Sur (27.5 % de la zona de análisis).
- Segmentador clásico 0.1: asfalto 22,201 m², concreto 731 m², desconocido 1,351 m², vegetación 1,284 m², otro 12,284 m²
  (solo dentro de la parte cubierta). Tiempo 171 s CPU. Superposición: `docs/evidencias/oam-periferico-clasico-v1.jpg`.
- **Revisión visual:** la calzada se detecta bien, pero el asfalto se extiende a **estacionamientos y patios contiguos**
  → sobrestimación de la carpeta vial. Sin polígonos de referencia aún: **no hay error cuantificado**.
- Siguiente: (1) restringir a calzada (excluir áreas pavimentadas contiguas que no son vialidad); (2) referencia manual
  independiente en `/anotar.html` y `python3 -m platinus.validacion areas`.

### Iteraciones de restricción a calzada (misma imagen, segmentador clásico)
| Versión | Método | asfalto_m2 (calzada) | pavimento contiguo m² | Evidencia |
|---|---|---|---|---|
| v1 | zona ±25 m + ampliación | 22,201 | — | `oam-periferico-clasico-v1.jpg` (incluye estacionamientos) |
| v2 | envolvente lanes×3.6 m OSM | 8,815 | 12,578 | `-v2.jpg` (recorta carriles exteriores reales) |
| **v3** | **ancho medido en imagen** (transectos c/2 m, mediana móvil 80 m) | **12,300** | 9,093 | `-v3.jpg` |
Ancho de calzada medido (mediana por vía OSM): 14.0–21.1 m. v3 visualmente coherente; muescas por vehículos/sombras en el
tramo oriente (posible subestimación local). **Error aún no cuantificado**: falta referencia manual independiente.

### Prueba de referencia digitalizada por IA (recorte r05, 70 × 70 m) — 2026-12-01
- Herramienta: `scripts/referencia_visual.py` (recortes con cuadrícula de 10 m → vértices en píxeles → GeoJSON).
- Resultado en r05: referencia 1,771 m², algoritmo v3 1,647 m² (−7.0 %), **IoU 0.644**. Comparación: `docs/evidencias/ref-visual-r05.png`
  (verde ambos, azul solo algoritmo, naranja solo referencia).
- Conclusión: la digitalización visual por IA tiene ±1–2 m de error en bordes (≈ ±10–15 % del área): **no sirve como
  referencia para demostrar error < 5 %**. Se requiere referencia humana cuidadosa (zoom alto) o medición de campo.
- Defecto del algoritmo detectado: **sombras de árboles** sobre la calzada se clasifican como no-asfalto → huecos
  (subestimación). Corrección en curso (rellenar sombras acotadas por asfalto a ambos lados del transecto).

### Medición contextual v5.1 (docs/CONTEXTO_IA.md) — 2026-12-01
**Banco sintético** (`scripts/evaluar_contexto.py`, 12 escenas, semilla 67; `docs/evaluacion/contexto.md`):
| Modelo | Verdad m² | Total m² | TP inferido | FP inferido | FN m² | IoU | Error % |
|---|---|---|---|---|---|---|---|
| clásico (sin contexto) | 11,491 | 11,088 | 0 | 0 | 572 | 0.936 | −3.5 |
| contextual v5.1 | 11,491 | 11,526 | 417 | 0 | 88 | 0.982 | +0.3 |
Puente −20.3 %→−0.03 %, follaje −23.2 %→−0.04 %, vehículos −10.5 %→−0.03 %; FP 0 en todas (camellón incluido); débil:
ensanche con estacionamiento (IoU 0.82). Cifras sintéticas: no acreditan precisión en campo.

**Imagen real OAM (Periférico Sur):** v3 12,300 m² → v5.1 total 13,379 m² (directo 13,370, inferido 9), incierto 1,510 m²,
excluido 8,029 m²; bordes: 34 estaciones fiables, 25 interpoladas, 21 inciertas. Recorte r05 vs referencia aproximada por IA:
1,825 vs 1,771 m², IoU 0.727 (v3 0.644). Superposición: `docs/evidencias/oam-periferico-v51.jpg`. Las sombras de árboles ya
quedan como asfalto (el segmentador las clasifica como asfalto oscuro); los huecos no explicados quedan en **incierto (gris)**,
no se suman. **Error real aún no cuantificado** (falta referencia humana/campo).

### Modo híbrido (puntos de control) vs medición por imagen — Periférico Sur (2026-12-01)
Consistencia con la medición automática v5.1 (no exactitud de campo); tramo cubierto ~600 m, pocas estaciones fiables:
estimado −49.6 %; 4 puntos propuestos −9.5 %; 4 puntos en extremos +7.8 %; cada 50 m +6.2 %; cada 25 m (5 puntos) +4.6 %.
Bordes: distancia media 0.18–1.45 m según puntos. El eje OSM está descentrado hasta 6 m → anchos por lado obligatorios.
Detalle: `docs/evaluacion/hibrido.md`.

### Eje actual frente a ortofoto histórica de INEGI (#118)

Se muestrea cada way OSM en tramos de hasta 25 m y una banda de ±3 m.
Con ≥90 % de superficie clasificada y <20 % de asfalto directo,
una imagen INEGI de más de cinco años deja el tramo como incierto.
Poca evidencia puede ser obra posterior, sombra, material, desalineación
o un error del clasificador. El aviso expresa esa incertidumbre y no
atribuye fecha de construcción. Los huecos de imagen no activan la regla.
Los tramos marcados quedan fuera de la calibración del estimado.

Prueba sintética en `tests/test_unificada.py`: dos calzadas del mapa actual
y una ortofoto histórica que muestra solo la primera mitad longitudinal
de cada una. Se conservan aproximadamente 7,000 m² medidos y se marcan
aproximadamente 7,000 m² como inciertos. Aún falta un caso real con fecha
de construcción y huella verificadas.

### Lote reproducible de bulevares con INEGI 1 m (#119)

```sh
PLATINUS_INDICE_OSM=data/indice_hermosillo.sqlite \
  PLATINUS_DATA_DIR=data/inegi_lote \
  python -m scripts.medir_bulevares_inegi --limite 10
```

El orden se determina por la longitud de ejes de los bulevares de clase
troncal, primaria o secundaria del catálogo OSM. También se pueden
indicar nombres exactos. El directorio de datos dedicado mantiene esta
corrida separada de otras ortofotos registradas. Se reutilizan las hojas
descargadas y el CSV se guarda tras cada vialidad. Una segunda corrida
reanuda el lote y vuelve a intentar las filas con errores.

El CSV separa m² medidos, inferidos, inciertos y estimados. La cobertura
es la fracción de la superficie de referencia OSM bajo huella de imagen.
La razón m²/m divide la suma medida, inferida y estimada por la longitud
del corredor. Una alerta marca cobertura <90 % o razón fuera de [6, 60].
Son criterios de revisión, no errores medidos contra una referencia.

Verificación local: pruebas de ráster, medición unificada, reanudación y
alertas. La primera corrida se detuvo por falta de memoria al procesar un
recorte de unos 86 millones de píxeles en Solidaridad. El reintento conservó
las cuatro ortofotos en caché y produjo la primera fila de
[`inegi_bulevares.csv`](evaluacion/inegi_bulevares.csv). El área medida es la
clasificada sobre la ortofoto histórica. La cobertura de imagen y el cociente
m²/m son métricas descriptivas. Quedan pendientes las demás vialidades y la
comparación con una referencia independiente.

## Consistencia INEGI 1 m (2010) vs OAM (~6.5 cm, 2020), issue #123

Se registró OAM en un directorio aparte (`data/oam_cmp`, fuera de git) con
las funciones del vigía. El catálogo STAC de OAM devuelve una sola imagen
sobre Hermosillo (id `5e223b4e50259f000541fc3c`, CC-BY-4.0, 2020-01-17,
GSD 0.065 m, huella de unos 0.32 km², autor tirogue). Está contenida en la
huella INEGI ya registrada. El script
[`comparar_inegi_oam.py`](../scripts/comparar_inegi_oam.py) mide cada
vialidad prioritaria con ambas carpetas (medido + inferido, recortado a la
huella común) y escribe [`inegi_vs_oam.csv`](evaluacion/inegi_vs_oam.csv).

Resultado (2026-12-01): n = 0, media y p90 de |dif_pct| sin dato. Ninguna
de las vialidades prioritarias alcanza 30 % de cobertura OAM. La mayor
intersección es Boulevard Solidaridad con unos 1.7e3 m² de zona (0.1 %);
las demás no intersectan. El CSV queda solo con encabezado. No se baja el
umbral para forzar muestras. La comparación se activará si OAM publica más
imágenes (rerun reanuda y no recalcula filas existentes).

Cuando haya filas, el resumen se reporta como consistencia entre imágenes,
no verdad de campo: dos clasificaciones de imágenes de fechas y resolución
distintas pueden diferir por cambios reales de la vía entre 2010 y 2020.

## Lote INEGI prioritarias + Periférico Sur (issue #126, motor 45634f6, 2026-12-02)
- 52 vialidades, 0 errores del motor. Tiempo total de cómputo: 1831 s (suma de `tiempo_s`).
- m2 medido 5 105 819; inferido 45 999; incierto 1 050 096; estimado 253 599 (`docs/evaluacion/prioritarias_inegi.csv`).
- Cobertura de imagen 0 % (sin ortofoto INEGI): Calle Nayarit, Calle José Carmelo, Paseo Río Sonora Norte/Sur,
  Camino del Seri, Boulevard Francisco Serna, Avenida Mazatán, Avenida Quintana Roo.
- m2/m fuera de [6,60] (criterio provisional): Calle Leandro P. Gaxiola 5.78, Vado del Río 4.69 y las de cobertura 0 con 0.0.
- Sin referencia independiente: son cifras del motor, no validación de precisión.

> 2026-12-02: las 8 vías con 0 % de cobertura se debían a una TopologyException en la hoja H12D41d1 (corregido en `contexto._interseccion_robusta`); re-medidas, 100 % de cobertura.
## Indicadores automáticos de consistencia, 51 prioritarias (issue #129, 2026-12-02)

**No es verdad de campo.** Son chequeos internos de coherencia sobre la medición unificada con ortofotos INEGI 2010
([`validar_prioritarias.py`](../scripts/validar_prioritarias.py), [`validacion_prioritarias.csv`](evaluacion/validacion_prioritarias.csv)).
Una vía "confiable" solo significa que no disparó alertas; no implica error < 5 %. Umbrales heurísticos sin fuente
(constantes en `platinus/validacion.py`). Indicadores: m²/m vs. rango de ancho por carriles OSM (con holgura 0.8×–1.5×),
fracción incierta, p90/p10 del ancho local (segmentos de 25 m), coherencia entre calzadas de sentido único, aviso de
tramos sin evidencia en imagen antigua (solo bandera; el área no se expone fuera de `unificada`) y diferencia entre hojas
contiguas medidas por separado en el solape (≥ 2000 m², máx. 3 pares por vía; consistencia, no verdad).

Resultado (n = 51): confiable 1, revisar 41, insuficiente 9.
- Insuficiente (imagen explica < 50 % del total; casi todo estimado/incierto): Calle Nayarit, Calle José Carmelo, Paseo Río
  Sonora Norte y Sur, Camino del Seri, Vado del Río, Boulevard Francisco Serna, Avenida Mazatán, Avenida Quintana Roo.
- Motivos de "revisar" (una vía puede tener varios): m²/m fuera del esperado 34, incierto > 15 % 15, tramos sin evidencia
  2010 9, calzadas incoherentes 6, hojas difieren > 15 % 6, saltos de ancho 5.
- Lectura: m²/m fuera de rango suele indicar carriles OSM subetiquetados, bahías o cruces, no necesariamente error; hay
  que contrastar con referencia independiente (#117). Medido, inferido, estimado e incierto se mantienen separados en el CSV.
