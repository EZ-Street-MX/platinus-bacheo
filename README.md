# PLATINUS — Cuantificación de carpeta asfáltica (Hermosillo, Son.)

Aplicación (en desarrollo) que, a partir del **nombre de una vialidad**, calculará los **m² de carpeta asfáltica**
considerando longitudes, anchos variables, carriles, curvas e intersecciones, y excluyendo camellones,
banquetas, áreas verdes y concreto hidráulico. Las cifras siempre indicarán su fuente; no se reportará
precisión sin validación de campo.

> Estado: **Fase 0** — entorno de trabajo listo, aplicación sin iniciar. Ver `PROJECT_STATUS.md`.

## Estructura
| Ruta | Contenido |
|------|-----------|
| `AGENTS.md` / `CLAUDE.md` | Reglas permanentes para Codex/ChatGPT/Claude |
| `HANDOFF.md` | Relevo entre sesiones/IA |
| `PROJECT_STATUS.md`, `TASKS.md` | Avance y tareas por prioridad |
| `docs/DECISIONS.md` | Decisiones técnicas |
| `.claude/skills/` | Conocimiento especializado bajo demanda |
| `scripts/` | `setup-tools.sh` (RTK), `docs.sh` (Context7 con caché), `cached_fetch.sh` (HTTP con caché) |

## Herramientas de desarrollo
- **RTK** (OSS, Apache-2.0): comprime salidas de terminal. `bash scripts/setup-tools.sh`.
- **Context7**: documentación de librerías. `scripts/docs.sh search shapely "buffer"`.

## Fuentes de datos previstas
OpenStreetMap (© OpenStreetMap contributors, ODbL) vía Overpass/Nominatim; INEGI; ortofotos con licencia compatible.
