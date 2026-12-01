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
5. Licencias: uso personal no comercial (se permiten datasets/pesos NC con atribución). **Prohibida** la extracción
   automatizada de servicios que la vetan (Google, Bing, Mapbox, Esri). Google Earth solo como visor de KML.
6. El programa no usa LLMs en operación normal.

## Forma de trabajar
- **Inicio**: leer `HANDOFF.md` y `TASKS.md`; no repetir lo ya registrado (resultados en `docs/`, decisiones en `docs/DECISIONS.md`).
- **Ante un bloqueo** (rol investigador/arquitecto): cuestionar el método, ≥ 5 alternativas distintas (incl. otras
  industrias), descomponer el problema, comparar precisión/costo/velocidad/automatización/legalidad, **prueba de concepto
  con datos reales** antes de descartar, registrar resultados negativos en `docs/research/`. Debate entre agentes: issue #112.
- **Eficiencia**: búsquedas acotadas, lectura por rangos, datos grandes por script, salidas cortas, pruebas específicas,
  respuestas breves (citar `ruta:línea`), caché para consultas externas (`scripts/cached_fetch.sh`, `scripts/docs.sh`),
  sin dependencias ni agentes innecesarios, máx. 3 reintentos por fallo.
- **Modelos**: económico (Haiku / mini) para búsqueda y resúmenes; principal (Sonnet / Codex) para desarrollo; experto
  (Opus) solo para arquitectura, geodesia difícil o fallos tras 3 intentos; documentar lo resuelto y volver al principal.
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
