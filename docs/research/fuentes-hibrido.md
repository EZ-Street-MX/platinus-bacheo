# Fuentes para puntos de control y anchos del modo híbrido

Revisión documental del 1 de diciembre de 2026. Los puntos se refieren a
una calzada y estación, con anchos izquierdo y derecho, origen, fecha y método.
La disponibilidad de un dato, el permiso de uso y su exactitud métrica se
comprueban por separado.

## Google Earth y trazado en OSM

- **Google Earth Pro.** La ayuda documenta el uso de la regla para longitudes
  y áreas y cómo guardar una medición en el programa. Los términos adicionales,
  en *Prohibited Conduct*, restringen copiar contenido salvo permiso aplicable,
  la descarga masiva y crear o ampliar conjuntos cartográficos para servicios
  sustitutos o sustancialmente similares. El addendum de Earth Pro restringe
  «extract any Google Content to be used outside of the Services» salvo lo
  previsto en la documentación o acordado por escrito. La mención de KML local
  en la cláusula sobre contenido del usuario se refiere a la licencia que el
  usuario concede a Google. Permiso para incorporar a PLATINUS mediciones
  exportadas o un inventario trazado sistemáticamente sobre esa imagen
  **no verificado**. La regla es una herramienta de consulta y sus medidas
  dependen de la imagen y del terreno.
  [Ayuda de Earth Pro](https://support.google.com/earth/answer/148134?hl=en) · [Términos adicionales](https://www.google.com/help/terms_maps-earth/) · [Earth Pro, addendum](https://www.google.com/earth/licensepro.html)
- **Bing y Esri en iD.** La documentación comunitaria de OSM recoge el permiso
  de Bing para trazar contribuciones a OSM y el uso de Esri World Imagery y
  Clarity en los editores. Usar solo el fondo habilitado para la ubicación,
  comprobar fecha y desalineación y registrar la fuente en el changeset.
  El permiso de edición de OSM no autoriza descargar el fondo ni hacer un
  inventario externo a partir de sus teselas.
  [Bing en OSM](https://wiki.openstreetmap.org/wiki/Bing_Maps) · [Esri en OSM](https://wiki.openstreetmap.org/wiki/Esri_World_Imagery)
- **Maxar/Vantor.** La ficha de OSM documenta permisos históricos de trazado
  y retiradas de capas. La disponibilidad actual de una capa directa y su
  permiso para Hermosillo quedan sin verificar. La presencia de un mosaico
  Vantor dentro de un servicio de Esri no extiende los permisos a la colección
  directa del proveedor.
  [Maxar en OSM](https://wiki.openstreetmap.org/wiki/Maxar) · [World Imagery](https://www.arcgis.com/home/item.html?id=10df2279f9684e4a9f6a7f08febac2a9)
- **Datos publicados en OSM.** La base resultante se puede reutilizar bajo
  ODbL, con atribución y las obligaciones de compartir la base derivada
  cuando apliquen. Esto no cambia la licencia de las imágenes. La coincidencia
  entre un dato OSM trazado y su imagen de origen no es validación independiente.
  [Licencia y atribución OSM](https://www.openstreetmap.org/copyright)

## Fuentes de geometría y superficie

| Fuente | Comprobación | Uso candidato y pendiente local |
|---|---|---|
| Overture Transportation | El esquema incluye reglas opcionales `width_rules`, `lanes` y `road_surface` en segmentos, con procedencia. El tema es ODbL. | Recortar una versión por la huella urbana y contar longitud con datos no nulos y procedencia distinta de OSM, por campo y corredor. Presencia de valores adicionales en Hermosillo **no verificada**. [Esquema](https://docs.overturemaps.org/schema/reference/transportation/segment/) · [Licencia](https://docs.overturemaps.org/attribution/) |
| Microsoft Road Detections | Publica líneas de carreteras detectadas por región bajo ODbL. Su métrica de conectividad evalúa la red. | Comparar ejes y detectar huecos. Una línea sin bordes carece de ancho de calzada. Cobertura y fecha exactas de detecciones en Hermosillo **no verificadas**. [Road Detections](https://github.com/microsoft/RoadDetections) |
| Microsoft Building Footprints | Colección global de polígonos de edificios bajo ODbL. | Posible apoyo para detectar errores de segmentación en edificios. Los polígonos de edificios carecen de información de ancho vial. Completitud y fecha urbana **no verificadas**. [Building Footprints](https://github.com/microsoft/GlobalMLBuildingFootprints) |
| INEGI LiDAR y MDE | El visor diferencia el CEM nacional de 15 m, MDE y LiDAR. INEGI lista productos de 1.5 m y nubes de puntos para distintos levantamientos. | En Hermosillo, disponibilidad de MDE de hasta 1 m, nube, densidad, fecha y enlace directo **no verificados**. Si aparece una nube, inspeccionar densidad en suelo, separación y precisión vertical de retornos frente a guarniciones medidas. Un ráster de 5–15 m puede orientar el relieve general. [Visor](https://inegi.org.mx/app/geo2/elevacionesmex/) · [Productos](https://www.inegi.org.mx/programas/mde/) |
| Mapillary y KartaView con OpenSfM | Las imágenes se publican bajo CC BY-SA. OpenSfM acepta GPS y puntos de apoyo para georreferenciar. | Ensayar solo secuencias solapadas con ambos bordes visibles y escala contrastada. Los metadatos GPS por sí solos pueden sesgar la escala transversal. Exactitud publicada transferible al ancho de Hermosillo **no verificada**. [Mapillary](https://help.mapillary.com/hc/en-us/articles/115001770409-CC-BY-SA-license-for-open-data) · [KartaView](https://kartaview.org/terms) · [OpenSfM](https://opensfm.org/docs/gcp.html) |

## Muestreo y criterio de decisión

El manual FHWA HPMS documenta el muestreo de secciones y el uso del ancho
predominante para reportar carriles. Para estimar área en PLATINUS conviene
partir de tramos homogéneos y medir donde cambie el ancho, en calzadas
separadas, ensanches y aproximaciones a cruces. Interpolar por cada lado solo
dentro del tramo homogéneo. Empezar con estaciones representativas y añadir
puntos allí donde la revisión revele cambios. Reservar antes del ajuste una
muestra estratificada de estaciones independientes, incluidas curvas y
entronques. Comparar ancho absoluto, sesgo de área y distancia de bordes;
reportar cobertura y cantidad de controles junto con el error.
[Manual FHWA HPMS](https://www.fhwa.dot.gov/policyinformation/hpms/fieldmanual/page05.cfm)

Los controles de Periférico Sur tomados de la ortofoto miden concordancia
con la imagen. Para cuantificar exactitud, conservar por separado los anchos
medidos en campo o trazados por una persona de forma independiente.
