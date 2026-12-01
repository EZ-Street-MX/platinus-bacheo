# Evidencia a nivel de calle

`platinus.mapillary.evidencia` puede aportar un indicio de material al analizar un tramo representado como
`LineString` GeoJSON WGS84. El resultado no modifica áreas de ortofoto, etiquetas de OSM ni el presupuesto.
La búsqueda usa la geometría calculada de la foto y exige distancia de hasta 15 m al eje. Si no hay cobertura,
respuesta útil, o la textura es ambigua, el módulo se abstiene.

## Acceso voluntario

1. Consulta el [portal de desarrolladores de Mapillary](https://www.mapillary.com/developer/) y crea una
   aplicación de acceso según las instrucciones de su [API v4](https://www.mapillary.com/developer/api-documentation/).
2. Configura el token propio como `MAPILLARY_TOKEN` solo en el entorno donde se ejecuta PLATINUS. Sin token,
   la función devuelve `estado: desactivado` y no hace peticiones. No publiques el token ni lo guardes en git.
3. Pasa geometrías de hasta 1000 m; para datos del motor, utiliza el eje del segmento, no su polígono.

Las miniaturas se descargan a memoria desde el CDN indicado por la API y se descartan tras el análisis.
El caché en disco conserva el resultado derivado por ID y versión de la heurística, sin miniaturas ni token.
La salida incluye ID de foto y enlace para consultar su atribución. Antes de usar el resultado externamente,
identifica y acredita la contribución desde la página de la foto según la licencia aplicable. Consulta
[las licencias de Mapillary](https://help.mapillary.com/hc/en-us/articles/115001770409-Licenses)
y [los términos de la plataforma](https://www.mapillary.com/terms). Este módulo no redistribuye imágenes.

## Alcance de la evidencia

Se analiza la parte central inferior de la imagen. Las juntas transversales periódicas en una superficie
clara aportan evidencia de concreto. Un tono oscuro, textura moderada y falta de juntas aportan evidencia
débil de asfalto. La confianza es una categoría heurística, no una probabilidad validada. Carriles vecinos,
cámaras fuera del eje, marcas viales, juntas de reparación, sombras y pavimento húmedo provocan errores.
Verifica una muestra local antes de usarlo para decisiones de obra. Las pruebas simularon la API y las losas;
no se consultó cobertura de Hermosillo sin el token del usuario.
