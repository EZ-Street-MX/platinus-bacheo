# CLAUDE.md

@AGENTS.md

## Específico de Claude Code
- Skills en `.claude/skills/` se cargan solo cuando aplican; no leerlas por adelantado.
- RTK reescribe comandos Bash automáticamente (hook PreToolUse) para comprimir salidas; si `rtk` no está, el hook no hace nada.
  Instalación/recuperación: `bash scripts/setup-tools.sh`.
- Docs de librerías: skill `context7-docs` (CLI con caché, sin servidor MCP).
- Antes de afirmar que algo funciona: skill `verification-before-completion`.
- Al cerrar: actualizar `HANDOFF.md`, `PROJECT_STATUS.md`, `TASKS.md` y hacer commit + push a la rama asignada.
