# Medición de superficie vial en Hermosillo

La unidad de trabajo es la calzada, con un eje, un ancho variable a cada lado,
huecos y exclusiones. El eje OSM sirve para localizar observaciones. La suma de
m² requiere polígonos sin solapes, resolución de intersecciones y cobertura
explícita por tramo. Una fuente capaz de ubicar bordes puede dejar el material
sin confirmar. Conviene contabilizar los m² de calzada y registrar esa
incertidumbre por separado.

| Alternativa | Precisión a verificar | Costo relativo | Velocidad y automatización | Viabilidad legal |
|---|---|---|---|---|
| Video de celular calibrado y GPX | Sensible a pendiente, cámara, oclusión y GPS | Bajo con equipo propio | Adquisición continua; revisión de bordes dudosos | Grabación propia con permisos aplicables y tratamiento de rostros y placas |
| Control transversal con cinta, láser o GNSS | Referencia de ancho por estación | Bajo en equipo, alto en horas | Muestreo manual; integración automática con eje | Requiere acceso seguro y autorización cuando proceda |
| Fotogrametría de dron propio | Puede resolver bordes y cruces; comprobar escala con control independiente | Medio a alto | Buena por zona; mosaicos y revisión automatizables | Sujeta a permisos de vuelo, restricciones locales y privacidad |
| Imágenes aéreas abiertas aportadas por terceros | Depende del tamaño de píxel, fecha y ortorrectificación | Bajo si existe cobertura | Alta en zonas cubiertas | Verificar licencia y atribución por escena |
| Inventario vial o planos de obra con geometría | Puede tener anchos levantados; inspeccionar vigencia y correspondencia con lo construido | Bajo si ya existe acceso | Importación rápida tras normalizar información | Confirmar permiso de reutilización |
| LiDAR móvil propio | Distancia y elevación observables; verificar montaje, trayectoria y bordillos | Alto | Adquisición continua y procesamiento por lotes | Acceso propio y tratamiento de datos de vía pública |
| OSM y ancho por carriles | Cobertura inicial; incertidumbre alta donde falten anchos o polígonos | Bajo | Rápida y automatizable en toda la ciudad | Datos bajo ODbL con atribución y obligaciones aplicables |

Probar primero video propio para producir anchos sobre estaciones OSM, con
mediciones independientes para conocer el error. El ensayo de campo debe cubrir
calzadas divididas y no divididas, pendientes, curvas, cruces y sombras. Medir
también porcentaje de fotogramas utilizables, tiempo de revisión y cobertura.
Usar dron o trazado humano para cruces, ensanches y casos donde la aproximación
plana falle. Mantener como estimados los tramos sin observación verificable.

---
**Nota de integración (Claude, 2026-12-01):** propuesta redactada antes de la condición de automatización completa.
Coincide con la conclusión de Claude (ESTRATEGIA_HIBRIDA §8): sin una fuente capturada o aportada (video, dron, campo,
imagen de terceros) solo es posible estimación con incertidumbre explícita. El PoC de video (`platinus/video_ancho.py`,
rama `codex/ancho-video`) **no se integra** por contradecir la condición de cero trabajo manual; queda archivado en esa rama.
