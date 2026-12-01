# CLAUDE.md

@AGENTS.md

## Solo Claude Code
- Modelo por defecto Sonnet (`.claude/settings.json`); subagentes en `.claude/agents/` (explorador=Haiku, desarrollador/revisor=Sonnet,
  arquitecto=Opus). En Opus, delegar lo rutinario.
- Hooks: RTK comprime salidas Bash (inerte si no está; `bash scripts/setup-tools.sh`); el hook Stop registra consumo en
  `.cache/usage.csv` (copiar a `metrics/` al cerrar).
- Skills bajo demanda: `context7-docs` (docs de librerías), `verification-before-completion` antes de afirmar que algo funciona.
- Entorno cloud: hosts de red permitidos en el entorno `platinus-bacheo`; GitHub vía `gh api` (REST).
