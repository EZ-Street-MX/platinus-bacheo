# Cómo medir los m² de calzada de Hermosillo sin una ortofoto oficial

## Propuesta independiente

Construir un inventario por calzada y tramo con cuatro componentes: eje y
conectividad, geometría de bordes, exclusiones y referencia de validación.
Guardar por separado la cobertura de cada fuente, fecha, resolución y estado
de evidencia. El indicador principal son los m² de calzada. El material
puede quedar sin determinar. Si se pide una cifra de asfalto en sentido
estricto, registrar qué superficies tienen material confirmado.

| Alternativa | Exactitud potencial y límite | Costo | Velocidad | Automatización | Viabilidad legal |
|---|---|---|---|---|---|
| Estimación de red OSM con bandas de ancho | Ancho incierto donde faltan datos; útil como línea base | Bajo | Ciudad completa desde el índice | Alta | ODbL y atribución |
| Planos conforme a obra o inventario municipal de pavimentos | Posibles anchos y límites levantados; vigencia y escala variables | Bajo si se entregan | Rápida por lote digital | Media | Permiso de entrega y reutilización por confirmar |
| Escenas abiertas independientes de archivo | Bordes visibles según GSD, sombras, sesgo de ortorrectificación y fecha | Bajo | Rápida donde hay cobertura | Alta con revisión | Licencia por activo y atribución |
| LiDAR aerotransportado abierto | Puede revelar discontinuidades si la densidad y precisión vertical resuelven bordillos | Bajo si existe archivo | Media | Media | Permiso y cobertura por verificar |
| Fotogrametría propia con dron | Puede resolver bordes a escala fina si el ajuste y controles son adecuados | Medio o alto | Por sectores | Media | Permisos de vuelo, protección de datos y espacio aéreo |
| Cartografía móvil con fotos solapadas | Exactitud condicionada por escala, oclusión, cámara y trayectoria | Medio en revisión | Por recorridos | Media | Licencia de fotos, permiso de captura y privacidad |
| Anchos independientes a pie o con equipo topográfico | Referencia directa a escala de sección; no cubre todo sin campaña | Bajo por piloto, alto por ciudad | Lenta | Baja en captura, alta en integración | Acceso seguro y permiso donde corresponda |

### Piloto con datos gratuitos

1. Ejecutar la estimación de toda la red y guardar polígonos, exclusiones y
   unidades de reporte. Usar unión geométrica en UTM 12N para evitar contar
   dos veces carriles, cruces o corredores con nombres superpuestos.
2. Ejecutar la medición automática en la huella abierta del Periférico Sur.
   Seleccionar tramos por calzada dividida, curva, cruce y oclusión. Guardar
   línea base, medición sobre imagen y revisión independiente como capas
   separadas, y conservar la zona común de evaluación.
3. Simular distintos presupuestos de controles con puntos obtenidos de esa
   imagen. Reportar concordancia, área y distancia de bordes, junto con el
   número de estaciones y la cobertura observada. Apartar estaciones de
   contraste antes de ajustar. La prueba sigue siendo de concordancia
   aunque se pruebe sobre puntos reservados de la misma imagen.
4. Investigar en paralelo si existe un inventario municipal con anchos y
   planos georreferenciados. Buscar al menos una referencia de campo o un
   trazado humano independiente, con instrucciones precisas sobre límites
   en cruces y exclusión de banquetas y camellones. Un trazado humano sobre
   la misma escena evalúa la extracción de bordes visibles y comparte los
   errores de georreferenciación de esa escena. La referencia en campo
   permite detectar ese sesgo.
5. Reportar MAE de ancho, error firmado de área, distancia de bordes y
   cobertura por estrato. Separar el área observada, inferida y estimada.
   Publicar un intervalo ciudad completa solo si la muestra independiente
   permite estratificar y ponderar su extrapolación. Guardar el diseño de
   muestra y reportar los estratos sin cobertura de validación.

La primera decisión es si el dato abierto permite medir bordes en los
estratos observados. La segunda es si una fuente independiente permite
calibrar la estimación fuera de esa huella. Mientras tanto, publicar la
estimación por tramo con su procedencia y cobertura, y conservar los
supuestos de ancho para revisión.

## Comparación posterior con Claude y Codex

- **Claude.** Coincidimos en la arquitectura con estimación para toda la
  ciudad y medición donde haya imagen habilitada. Sus pruebas con huellas
  de edificios y Sentinel-2 desaconsejan usarlos como sustitutos para medir
  bordes. La propuesta de aquí prioriza comprobar un inventario vial
  municipal antes de ajustar un modelo multifuente. Contra la conclusión
  fuerte de la sección 8, la evidencia respalda que las fuentes revisadas
  no cumplen los requisitos. No establece que se hayan agotado todos los
  posibles archivos ni que la imagen futura por sí sola garantice < 5 %.
  [Alternativas de Claude](alternativas-medicion.md) · [Estrategia](../ESTRATEGIA_HIBRIDA.md)
- **Codex.** Su propuesta histórica priorizaba video propio calibrado
  y anchos de campo. Ambos sirven como estudios de escala y validación
  si se autorizan, pero la captura repetida queda fuera del núcleo
  automático elegido. La propuesta de aquí usa el flujo operativo vigente
  y reserva datos de campo o trazado independiente para auditarlo.
  [Propuesta archivada en el PR #102](https://github.com/EZ-Street-MX/platinus-bacheo/pull/102/files)

Para resolver el desacuerdo sobre qué puede extrapolarse, ejecutar una
comparación ciega por estratos entre OSM, imagen y cualquier inventario
que se consiga. Usar estaciones geográficamente separadas de las de
calibración. Si solo se consigue el tramo del Periférico Sur, informar sus
resultados y dejar abierta la incertidumbre en el resto de la ciudad.
