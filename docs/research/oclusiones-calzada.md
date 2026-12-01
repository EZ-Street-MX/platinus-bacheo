# Pavimento bajo sombras, vehículos y follaje

Revisión de [CONTEXTO_IA.md](../CONTEXTO_IA.md), 1 de diciembre de 2026.

## Métodos que conviene contrastar

| Problema | Método local | Qué comprobar |
|---|---|---|
| Sombra en RGB | Usar luminancia relativa al pavimento cercano, cromaticidad RGB normalizada o proyección de log-cromaticidad, y continuidad de textura y bordes. Finlayson deriva una representación invariante bajo supuestos sobre iluminante y cámara. | El mosaico puede tener correcciones radiométricas distintas por tesela. Colores oscuros, humedad, cambios de mezcla asfáltica y negros saturados rompen los supuestos. El detector señala sombra candidata; necesita evidencia vial para sumar área. [Finlayson et al.](https://doi.org/10.1109/TPAMI.2006.18) |
| Follaje y sombra multibanda | Si existe infrarrojo cercano, usar NDVI como evidencia de vegetación, con umbrales calibrados por escena. RGB sin NIR admite contraste verde y textura como señales más débiles. | La copa puede cubrir camellón, banqueta o calzada. Estimar el suelo oculto a partir de ambos bordes, otra fecha alineada o referencia independiente. [USGS NDVI](https://www.usgs.gov/landsat-missions/landsat-normalized-difference-vegetation-index) |
| Sombra aprendida | Entrenar una segmentación compacta con anotación de sombra en ortos propias o abiertas autorizadas. Exportar ONNX para comparar inferencia local. | Aumentos de sombra ayudan al ensayo, pero no representan toda la variación real. Separar entrenamiento y prueba por vuelo y sector. Auditar licencias de imágenes, etiquetas y pesos. [ONNX Runtime](https://onnxruntime.ai/docs/execution-providers/) |
| Vehículos | Comparar componentes compactos con tamaño en metros y un detector de cajas orientadas. DOTA incluye vehículos pequeños y grandes, y limita el uso de datos según sus condiciones académicas y fuentes. | Auditar dataset y checkpoint concreto antes de descargar. Para pesos propios, usar imágenes con permiso y anotar por GSD. Medir cobertura del vehículo, confusión con techos y cajas extendidas fuera del pavimento. Comparar tiempo, memoria y calidad por tesela en CPU y GPU disponibles. [DOTA](https://captain-whu.github.io/DOTA/dataset.html) · [Detectores OBB](https://docs.ultralytics.com/tasks/obb/) · [Licencia Ultralytics](https://www.ultralytics.com/license) |
| Tramos ocultos | Construir transectos a partir del eje y exigir evidencia visible de la misma calzada a ambos extremos. Interpolar cada borde y cerrar huecos pequeños dentro de la máscara de oclusión. Modelos como RoadTracer sirven para contrastar conectividad. | La conexión del grafo no demuestra ancho. Evitar inpainting sin restricciones o tomar píxeles reconstruidos como observación. Limitar cierres a la misma calzada y respetar exclusiones geométricas. [RoadTracer](https://roadmaps.csail.mit.edu/roadtracer/) |

## Casos críticos del contrato

- La regla de continuidad «a lo largo del eje y/o del transecto» puede unir
  estacionamientos, accesos y calzadas paralelas. Exigir identidad de calzada
  y consistencia bilateral cuando la oclusión toque un borde. Conservar como
  inciertos los casos con evidencia de un solo lado y geometría ambigua.
- `GAP_MAX_M` limita la extensión, pero una isla, un puente, una intersección
  o una incorporación pueden estar dentro de un hueco corto. Cortar
  interpolación al cambiar la topología, ante exclusiones y cuando el ancho
  de entrada y salida difiera de forma incompatible con los bordes visibles.
- El registro multitemporal debe comparar la misma calzada con un error de
  alineación medido en puntos de chequeo. Si cambió la geometría o el desfase
  es del orden del ancho que se intenta recuperar, etiquetar ese sector como
  incierto. Mantener la fecha que respalda cada tramo.

## Protocolo de referencia

Preseleccionar zonas de evaluación con oclusiones, bordes visibles, cruces,
islas, estacionamientos y transiciones. Congelar versión, huella, tolerancia
geométrica y CRS antes de ejecutar. Pedir a dos personas que tracen
independientemente límites y exclusiones sin ver resultados del motor. Para
área oculta, apoyar el trazado con una segunda fuente alineada o medición
en campo y resolver discrepancias mediante adjudicación. Las zonas sin
evidencia suficiente se etiquetan como desconocidas y se reportan aparte.

Dentro de la huella ocluida y evaluable, medir en m² el verdadero positivo
(intersección inferido y referencia), falso positivo (inferido fuera de la
referencia) y falso negativo (referencia que el motor no recuperó). Si una
segunda fecha transforma parte de esa área en directa, reportarla por
separado y declararla recuperada al evaluar la salida final. Reportar área
desconocida, exceso y omisión por causa y sector, además de distancia de
bordes. Comparar el clásico, el contextual y el contextual sin cada detector
con las mismas zonas reservadas. Los puntos extraídos de la imagen del
Periférico Sur sirven para medir concordancia con esa imagen. La exactitud
requiere referencia de campo o trazado humano independiente.
