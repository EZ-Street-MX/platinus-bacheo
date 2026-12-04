# AGENTS.md — Reglas compartidas (Claude Code · Codex · ChatGPT · Claude local)

## Objetivo
**PLATINUS**: escribir el nombre de una vialidad de Hermosillo, Sonora, y obtener los m² **reales** de carpeta asfáltica
(cambios de ancho, curvas, cruces, ambos sentidos, sombras/vehículos/vegetación), excluyendo camellones, banquetas,
áreas verdes y concreto. El objetivo es fijo; **la metodología es flexible**. Estado y siguiente paso: `HANDOFF.md`.

## Condiciones del usuario (no negociables)
1. **Automatización completa**: sin videos/fotos, drones, campo, anchos o puntos manuales, dibujar/corregir polígonos,
   descargas manuales, solicitudes a dependencias ni servicios/APIs/imágenes de pago. Solo datos digitales y herramientas gratuitas.
2. Nunca longitud × ancho promedio supuesto como solución definitiva. Sin datos suficientes → **incertidumbre explícita**.
3. **No inventar** mediciones ni precisión; < 5 % solo con referencia real independiente; sintético ≠ real.
4. Reutilizar lo existente; no borrar funciones útiles; **sin funciones secundarias hasta resolver la medición**.
5. Licencias: proyecto escolar (preparatoria), uso educativo no comercial: se permiten datos, cuentas gratuitas y pesos NC/educativos con atribución. **Prohibida** la extracción
   automatizada de servicios que la vetan (Google, Bing, Mapbox, Esri). Google Earth solo como visor de KML.
   **Excepción (usuario, 2026-12-04):** Claude puede medir con computer use y la regla nativa de Google Earth Pro solo
   las muestras de validación GE01–GE30 (anchos) y GT (un tramo de 250 m por vía, área con el polígono de la regla),
   sin capturas ni exportes y nunca como fuente del motor ni a escala (skill `medir-google-earth`).
6. El programa no usa LLMs en operación normal.

## Forma de trabajar
- **Inicio**: leer `HANDOFF.md` y `TASKS.md`; no repetir lo ya registrado (resultados en `docs/`, decisiones en `docs/DECISIONS.md`).
- **Una tarea prioritaria a la vez.** Ante un bloqueo: cuestionar el método y probar con datos reales la alternativa más
  prometedora (no 5 por obligación); investigación extensa → issue `agente:chatgpt`; código independiente → issue `agente:codex`.
  Resultados negativos en `docs/research/`.
- **Consumo de tokens (prioridad alta)**: leer por rangos/grep, nunca archivos completos sin necesidad; salidas ≤ 30 líneas
  (`| tail`, `| head`, `-q`); pruebas relevantes primero (`-k`), suite completa solo antes de PR; procesamiento masivo con
  scripts Python; no consultar GitHub repetidamente; no esperar con sondeos ni ciclos de notificaciones (si hay que esperar: una sola espera `while kill -0 <PID>; do sleep 60; done`; nunca `pgrep -f`, se detecta a sí mismo); imágenes solo si
  son indispensables y reducidas; no repetir lo ya documentado; respuestas extremadamente breves; caché para consultas externas
  (`scripts/cached_fetch.sh`, `scripts/docs.sh`); máx. 3 reintentos por fallo.
- **Modelos**: Sonnet principal; Haiku para búsqueda/resúmenes; Opus solo con petición explícita o fallo tras 3 intentos.
  Subagentes solo si ahorran contexto real (tarea aislada y larga).
- **Cierre**: actualizar `HANDOFF.md` (≤ 60 líneas) y `TASKS.md`; commits pequeños con prefijo `[claude]`/`[codex]`/`[chatgpt]`;
  una rama por tarea (`<agente>/<tarea>`); no reescribir ramas ajenas; PR a `main`.

## Reparto
- **Claude (nube)**: dirección técnica, motor, integración, revisión y merge.
- **Codex**: issues `agente:codex` en orden `prioridad-1→3`, un PR por issue, sin esperar revisión entre issues.
- **ChatGPT**: investigación y revisión (`agente:chatgpt`), entregables en `docs/research/`.
- **Claude local**: pruebas y descargas en la computadora del usuario (`agente:claude-local`).
- Nunca dos agentes en el mismo issue; issues con etiqueta `en-pausa` no se toman.

## Convenciones técnicas
CRS de cálculo EPSG:32612; unidades en nombres (`area_m2`, `ancho_m`); cada cifra con fuente y fecha; datos y modelos
fuera de git (`data/`, `models/`, `.cache/`); secretos solo en variables de entorno; skills en `.claude/skills/`.
