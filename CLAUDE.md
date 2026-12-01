# CLAUDE.md

@AGENTS.md

## Específico de Claude Code
- Skills en `.claude/skills/` se cargan solo cuando aplican; no leerlas por adelantado.
- RTK reescribe comandos Bash automáticamente (hook PreToolUse) para comprimir salidas; si `rtk` no está, el hook no hace nada.
  Instalación/recuperación: `bash scripts/setup-tools.sh`.
- Docs de librerías: skill `context7-docs` (CLI con caché, sin servidor MCP).
- Antes de afirmar que algo funciona: skill `verification-before-completion`.
- Al cerrar: actualizar `HANDOFF.md`, `PROJECT_STATUS.md`, `TASKS.md` y hacer commit + push a la rama asignada.
- Modelo: proyecto configurado con Sonnet por defecto (`.claude/settings.json`); subagentes en `.claude/agents/` (Haiku/Sonnet/Opus).
  Si la sesión corre en Opus y la tarea es rutinaria, delegar a `desarrollador`/`explorador` o sugerir al usuario `/model sonnet`.

## Rol investigador
- Aplica la sección «Rol investigador y arquitecto» de AGENTS.md en cada bloqueo: ≥5 alternativas, matriz, pruebas de concepto, propuestas independientes de los tres agentes.
- **Condiciones indispensables** (AGENTS.md): automatización completa, sin trabajo manual del usuario, sin pagos; incertidumbre explícita; sin funciones secundarias hasta resolver la medición.
