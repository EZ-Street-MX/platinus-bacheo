# Reconstrucción contextual de calzada (medición v5) — contrato

Objetivo: medir la carpeta asfáltica **real** incluyendo la parte oculta por sombras, vehículos y follaje, sin rellenar
indiscriminadamente ni usar anchos constantes. Todo determinista y local; los modelos de visión son opcionales (ONNX).

## Principio
1. **Evidencia por píxel** (capas independientes, 0–1): `asfalto_visible`, `sombra`, `vehiculo`, `follaje`, `no_vial`
   (concreto, banqueta, tierra, techo, camellón permanente), `sin_dato`.
2. **Modelo geométrico por calzada** (eje OSM como guía): bordes `L(s)`, `R(s)` = desplazamiento perpendicular en
   función de la abscisa `s`. Se ajustan **solo con bordes fiables** (transición asfalto-visible → no-vial con gradiente
   fuerte y del mismo lado durante ≥ N estaciones). En tramos ocultos se **interpolan** entre estaciones fiables
   (lineal por tramos/spline robusta), con longitud máxima `GAP_MAX_M`; curvas se respetan porque los desplazamientos
   son relativos al eje curvo; ampliaciones/reducciones aparecen como cambios persistentes entre estaciones fiables.
3. **Explicación de cada píxel dentro de los bordes**:
   - asfalto visible → **directo** (verde)
   - sombra / vehículo / follaje con continuidad de calzada a ambos lados (a lo largo del eje y/o del transecto) → **inferido** (amarillo)
   - no-vial confirmado (concreto, camellón, banqueta) → **excluido** (rojo)
   - sin explicación o bordes interpolados más allá de `GAP_MAX_M` → **incierto** (gris)
   Fuera de los bordes: excluido (incl. `pavimento_contiguo`).
4. **Intersecciones**: los bordes de la vía se prolongan a través del cruce (interpolación entre estaciones fiables de
   ambos lados); el área de la calle transversal fuera de esos bordes no se cuenta. Cruces entre vialidades del lote:
   sin doble conteo (`vectorizar.deduplicar`).
5. **Multitemporal** (opcional): varias ortofotos co-registradas (desplazamiento estimado por correlación de fase;
   > 1 m → advertencia, no se combinan). Un píxel oculto en una fecha y visible en otra pasa a **directo** (fecha anotada).
   **Implementado** (`medicion.medir(..., ortos_adicionales=[Ortofoto])`, `medicion._recuperar_multitemporal`):
   - Por fecha adicional: `coregistro.estimar_desplazamiento` sobre la zona final; si > `COREG_MAX_M` o calidad baja
     → no se combina y se añade advertencia con fecha y desplazamiento. Si es compatible, se segmenta con el mismo
     segmentador en la zona trasladada y los polígonos de asfalto visible se devuelven al marco de la referencia
     (traslación vectorial exacta, sin re-muestreo de la imagen de salida).
   - Solo píxeles **dentro de los bordes de la referencia** (`contexto.reconstruir` ahora devuelve `calzada`) que
     eran inferido (sombra/vehículo/follaje) o incierto y son asfalto visible en alguna fecha → **directo**.
     Los bordes nunca se amplían con otras fechas; excluido/no-vial de la referencia no cambia (una obra nueva entre
     fechas no se cuenta). Clases disjuntas: sin doble conteo; el primer aporte por píxel gana.
   - Salida (solo si se pasan fechas adicionales; sin ellas el resultado es idéntico al anterior):
     `recuperado_multitemporal_m2` (ya incluido en `asfalto_directo_m2`), `fechas_multitemporal` (fechas que
     aportaron píxeles) y `cobertura_otras_fechas_pct`. `por_multitemporal` del desglose inferido sigue en 0
     (lo recuperado es directo, no inferido).
   - Sin dato en la referencia: **no se mide** con otra fecha en esta versión; `cobertura_otras_fechas_pct` solo
     informa qué % de lo no cubierto por la referencia sí cubre alguna otra fecha. Trabajo futuro: extender la medición.
   - API: `/api/medir` y `/api/lotes` aceptan `ortofoto_ids` (la primera es la referencia; `ortofoto_id` se mantiene).
     UI: selector múltiple "Fechas adicionales" y fila de recuperado/fechas; Excel: columnas nuevas.
   - Validación: solo sintética (`tests/test_multitemporal.py`, `scripts/evaluar_contexto.py --multitemporal`,
     `docs/evaluacion/contexto.md`). **No hay segunda fecha real disponible** (solo `data/oam/akiwik.tif`); con una
     sola imagen el resultado es el mismo que antes (regresión comprobada, ver informe de la tarea).

## Detectores (deterministas, parámetros en `config.py`, marcados "heurística, calibrar")
- **Sombra**: luminancia baja relativa al asfalto soleado vecino + cromaticidad conservada (rgb normalizado / c1c2c3 y
  razón azul) + textura compatible; opcional: dirección dominante de sombras de edificios (azimut solar) para validar forma.
- **Vehículo**: componentes compactos 3–14 m × 1.5–3.5 m, orientados ±25° al eje, contraste/saturación altos o
  techo claro, rodeados mayoritariamente de asfalto/sombra.
- **Follaje**: ExG/verdor alto cuya proyección a lo largo del eje queda **entre** estaciones con calzada visible a ambos
  lados y no coincide con el camellón OSM (hueco entre calzadas) ni con áreas verdes OSM permanentes.
- **Tonos de asfalto**: modelo por tramo (mezcla de grupos de brillo/textura adaptativa: nuevo, desgastado, bacheado, húmedo) — un
  cambio de tono dentro de bordes continuos no rompe la calzada; asfalto vs concreto por cromaticidad/brillo/juntas.

## Salida (además de la actual; no se elimina nada)
`asfalto_directo_m2`, `asfalto_inferido_m2` (desglose `por_sombra`, `por_vehiculo`, `por_follaje`, `por_multitemporal`),
`asfalto_total_m2 = directo + inferido`, `incierto_m2`, `excluido_m2`; `asfalto_m2` = total (compatibilidad);
`geometrias_clases`: `directo`, `inferido`, `excluido`, `incierto`; `bordes_calzada` (GeoJSON líneas L/R con banderas
fiable/interpolado). Clases raster disjuntas → sin doble conteo.

## Evaluación
- Escenas sintéticas parametrizadas (`platinus/escenas.py`): sombras de intensidad 20–80 %, árboles, edificios, postes,
  puentes, vehículos, curvas, intersección en cruz/T, camellón con y sin vegetación, cambios de tono, ampliación de carriles.
  Métricas: área recuperada correcta (TP inferido), falsos positivos (inferido fuera de la calzada real), IoU total, error de área.
- Imágenes reales: OAM CC BY (Periférico Sur) y las que se obtengan; referencia humana independiente (`/anotar.html`).

## Reparto
| Componente | Responsable |
|---|---|
| `platinus/contexto.py` (detectores + modelo de bordes + clasificación final) e integración en `medicion.py` | Claude (nube) |
| `platinus/escenas.py` + `scripts/evaluar_contexto.py` (generador y métricas) | Codex |
| Mapa 4 colores, API y Excel (directo/inferido/total/incierto) | Codex |
| `platinus/coregistro.py` multitemporal | Codex |
| Modelo ONNX con aumentos de sombra/vehículos; benchmark CPU/GPU local | Claude local |
| Investigación de métodos (sombras, oclusión, extracción de vías) y revisión independiente | ChatGPT |

### Interfaz de co-registro

`coregistro.estimar_desplazamiento(a, b, zona_utm)` devuelve `Registro(dx_m, dy_m, calidad, combinable, advertencia)`.
Los desplazamientos son el ajuste este/norte que lleva B al marco de A. La calidad es la relación pico/fondo de
la correlación de fase. Se usa el GSD más grueso y se rechazan registros con baja señal o más de `COREG_MAX_M`.

`combinar_evidencia(capas_por_fecha)` recibe primero la referencia, con máscaras booleanas `directo` y `oculto`.
Las fechas alternativas aportan `fecha`, `directo` ya alineado y, opcionalmente, `combinable`. Devuelve las máscaras
`recuperado` y `fecha` por píxel. Si dos fechas aportan el mismo píxel, conserva la primera en el orden indicado.
