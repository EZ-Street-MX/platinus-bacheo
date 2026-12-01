# AGENTS.md — Instrucciones compartidas (Claude Code · Codex · ChatGPT)

## Proyecto
**PLATINUS**: dado el nombre de una vialidad de Hermosillo, Sonora, calcular los m² de carpeta asfáltica
(longitudes, anchos variables, carriles, curvas, intersecciones), excluyendo camellones, banquetas,
áreas verdes y concreto hidráulico. **Nunca inventar mediciones ni porcentajes de precisión.**
Estado: aplicación funcional (modos automático, híbrido y estimado); ver `HANDOFF.md`.

## Condiciones indispensables del usuario (permanentes)
1. **Automatización completa**: el usuario solo escribe el nombre del bulevar. Prohibido depender de: videos o fotos,
   drones, campo, anchos o puntos manuales, dibujar/corregir polígonos, descargas manuales, solicitudes a IMPLAN/Catastro,
   APIs/imágenes/suscripciones de pago. Solo información digital disponible y herramientas gratuitas, local cuando convenga.
2. Medir la **carpeta asfáltica real** (cambios de ancho, curvas, cruces, ambos sentidos, sombras, vehículos, vegetación).
   **Nunca** como longitud × ancho promedio supuesto en la solución definitiva.
3. Meta < 5 % **solo si se demuestra** con referencia real independiente; no confundir pruebas sintéticas con mediciones.
   Sin información suficiente → **incertidumbre explícita**, nunca datos inventados.
4. Reutilizar lo existente; no eliminar funciones útiles. **Sin funciones secundarias hasta resolver la medición.**
5. Google Earth (u otra fuente) no es un objetivo; respetar términos de uso (sin extracción automatizada de servicios que la prohíben).

## Protocolo de colaboración (obligatorio)
1. **Al empezar**: leer `HANDOFF.md` → `PROJECT_STATUS.md` → `TASKS.md`. No re-analizar lo ya registrado.
2. **Reclamar tarea**: en `TASKS.md` marcar `[~] (agente, fecha)` antes de trabajar; no tomar tareas `[~]` ajenas.
3. **Antes de crear código**: buscar si ya existe (`rg`); registrar decisiones nuevas en `docs/DECISIONS.md`.
4. **Al terminar cada sesión/cambio**: reescribir `HANDOFF.md` (plantilla fija, ≤40 líneas), actualizar
   `PROJECT_STATUS.md` y `TASKS.md`. Commits pequeños con prefijo `[claude]`, `[codex]` o `[chatgpt]`.
5. Ramas: una por tarea (`<agente>/<tarea>`); no reescribir historia de ramas ajenas.

## Reglas de eficiencia
- No leer todo el repositorio; búsquedas acotadas y lectura por rangos.
- Archivos grandes/datos: procesar con scripts, no abrirlos completos.
- Salidas de terminal reducidas (`| tail`, `-q`). Pruebas específicas, no la suite entera.
- Respuestas breves; no pegar código completo en el chat (citar `ruta:línea`).
- Consultas externas con caché: `scripts/cached_fetch.sh` (HTTP) y `scripts/docs.sh` (Context7).
- Sin agentes paralelos innecesarios. Sin dependencias innecesarias.
- **El programa no usa LLMs en operación normal** si un algoritmo convencional resuelve el problema.

## Convenciones técnicas
- Python 3.11+ propuesto (por confirmar en `docs/DECISIONS.md`). CRS de cálculo: EPSG:32612 (UTM 12N).
- Unidades en nombres (`area_m2`, `ancho_m`). Cada cifra con fuente y fecha.
- Datos y modelos fuera de git (`data/`, `models/`, `.cache/`). Secretos solo en variables de entorno.
- Conocimiento especializado: `.claude/skills/*/SKILL.md` (Codex/ChatGPT pueden leerlos directamente cuando el tema aplique).

## Selección de modelos y razonamiento (regla permanente)
| Nivel | Claude | OpenAI | Usar para |
|---|---|---|---|
| Económico | Haiku (`explorador`) | modelo mini / ChatGPT rápido | búsqueda de archivos, extracción, resúmenes, clasificación, docs básica, revisiones simples |
| Principal | **Sonnet** (sesión por defecto, `desarrollador`, `revisor`) | Codex | desarrollo, UI, APIs, algoritmos geográficos estándar, pruebas, bugs habituales |
| Experto | Opus (`arquitecto`) | modelo de razonamiento alto | arquitectura compleja, matemáticas/geodesia difíciles, segmentación avanzada, bugs no resueltos tras 3 intentos, auditorías críticas |
- Tras resolver algo con el nivel experto: documentar en `docs/DECISIONS.md`/`docs/METODOLOGIA.md` y volver al nivel principal.
- Razonamiento mínimo suficiente; sin razonamiento extendido en tareas simples.
- Un solo agente por problema (salvo validación independiente explícita). Subagentes reciben solo rutas y tarea, no todo el contexto.
- Reintentos: máx. 3 por fallo, luego escalar o reportar. Scripts deterministas antes que IA.
- Compactar contexto al cerrar una fase, conservando decisiones en los archivos de memoria.
- Consumo: hook Stop escribe `.cache/usage.csv`; al actualizar HANDOFF copiarlo a `metrics/usage.csv` (`cp .cache/usage.csv metrics/`). Revisión de nuevas herramientas de optimización: 1 vez al mes (`TASKS.md` P-OPT).

## Reparto entre IAs
- **Claude Code**: dirección técnica, motor de cálculo, integración, revisión final y merge.
- **Codex**: módulos independientes con contrato definido (issues con etiqueta `agente:codex`), PRs a `main` que Claude revisa.
- **ChatGPT**: investigación y documentación (issues `agente:chatgpt`), entregables en `docs/research/`.
- Asignación y estado: issues de GitHub + `TASKS.md`. Nunca dos agentes en el mismo issue.

## Cola continua de Codex
Codex trabaja la cola de issues abiertos con etiqueta `agente:codex`, **en orden de etiqueta `prioridad-1` → `prioridad-2` → `prioridad-3`**
(empate: número de issue menor). Un PR por issue. Al terminar uno, toma el siguiente sin esperar revisión; si un issue depende
de otro sin integrar, ramifica desde la rama del PR del que depende y dilo en el PR. Claude revisa e integra.

## Alcance de uso y licencias
Uso **personal/interno, no comercial**: se permiten datasets y pesos con licencia no comercial (p. ej. CC BY-NC-SA: LoveDA,
OpenEarthMap) con atribución. **No** se permite descarga automatizada de imágenes de servicios cuyos términos la prohíben
(Google, Bing, Mapbox, Esri sin licencia), con independencia del uso. Imágenes: GeoTIFF aportado por el usuario o fuentes abiertas.

## Rol investigador y arquitecto (regla permanente para todos los agentes)
No solo programar: actuar como investigador, arquitecto de software e ingeniero geoespacial. Ante un bloqueo:
1. Cuestionar si la metodología actual es la mejor; el objetivo (m² reales de carpeta asfáltica en Hermosillo) es fijo,
   **la metodología es flexible** y puede cambiar por completo. No asumir que se necesitan ortofotos convencionales.
2. Investigar **al menos cinco alternativas técnicamente distintas**, incluidas soluciones de otras industrias
   (inventario vial, cartografía móvil, teledetección, catastro, conducción autónoma, agricultura de precisión).
3. Descomponer el problema en componentes independientes (geometría del eje, ancho, material, exclusiones, validación).
4. Comparar precisión, costo, velocidad, automatización y viabilidad legal en una matriz (`docs/research/`).
5. Hacer **pruebas de concepto** con datos reales antes de descartar una alternativa; registrar resultados aunque sean negativos.
6. Coordinar propuestas **independientes** de Claude, Codex y ChatGPT (issues separados) y luego compararlas con evidencia.
7. Si una metodología se bloquea, avanzar en otra sin detener el proyecto. Proponer alternativas sin esperar a que el usuario lo haga.
