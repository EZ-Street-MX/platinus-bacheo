# Reevaluación de Google Earth Pro (2026-12-04)

Fuentes, vía búsqueda (los hosts de Google están bloqueados en esta sesión, así que no se leyó el texto completo):
- Google Earth Additional Terms, «Prohibited Conduct» (vigentes desde 2025-06-05).
- Google Maps/Earth Additional Terms (modif. 2026-01-27).
- Geo Guidelines (about.google, «Using Google Maps, Google Earth and Street View»).

| Operación | Estado | Base |
|---|---|---|
| Descarga masiva o automatizada (capturas en lote, teselas, caché) | **Prohibida** | Earth: «mass downloading or creating bulk feeds»; Maps/Earth: «export, extract or scrape» (segunda fuente) |
| Análisis visual humano | Permitido | Uso normal del producto |
| Capturas o exportes sueltos para un trabajo escolar, con atribución | Permitido sin pedir permiso | Geo Guidelines: «research, education … without needing permission»; atribución obligatoria |
| Medición con la regla nativa, hecha por una persona | Permitido para uso personal | Función del producto; no copia contenido |
| Ver nuestros KML (polígonos INEGI) sobre la imagen | Permitido | El contenido es nuestro |
| Trazar polígonos KML sobre la imagen de Google y usarlos como datos | **Zona gris → requiere autorización** | «may not copy the content» salvo permiso o fair use; Google «can't tell you if your use is fair use» |
| Computer Use para operar Earth y medir o trazar en automático | **Requiere autorización; en la práctica prohibido** | Es acceso automatizado. Las mediciones a escala de 386 km exigen cientos de vistas, lo que equivale a descarga masiva |
| Exportar imágenes y pasarlas por nuestro modelo (segmentación) | **Prohibido a escala** (≈400–600 exportes de 4800 px a 0.3 m para 386 km) | Descarga masiva + extracción de datos |

Conclusión: no existe un procedimiento con Google Earth Pro que sea a la vez autónomo, a escala de 51 vías y permitido.
Lo permitido es humano (vista, regla, capturas sueltas con atribución). Autorización: Google solo ofrece la página de
permisos y no tiene un programa educativo que cubra extracción.

## Única opción permitida que usa imagen reciente de Google
Validación por muestreo hecha por una persona, con la regla nativa: ~30 estaciones aleatorias, ancho de borde a borde,
fecha de la imagen anotada. No se copian imágenes ni se trazan polígonos para el motor. Sirve como referencia de
ancho reciente para medir el sesgo, nunca como medición. Choca con la condición 1 del usuario (nada manual), que el
usuario tendría que relajar para validación. Si se hace: partición AJUSTE/PRUEBA como en validacion-licitaciones.

## Decisión del usuario (2026-12-04)
El usuario autoriza que Claude mida con computer use **solo** la muestra de validación GE01–GE30, con la regla nativa,
sin capturas ni exportes y sin usarla como fuente del motor ni a escala. El riesgo de términos lo asume el usuario;
la medición a escala de 51 vías sigue descartada. Procedimiento: skill `medir-google-earth`.
- Ampliación (mismo día): también áreas de un tramo de 250 m por vía (muestra GT, polígono de la regla), con los mismos límites.
