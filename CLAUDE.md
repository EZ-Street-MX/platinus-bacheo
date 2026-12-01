# CLAUDE.md

@AGENTS.md

## Solo Claude Code
- Modelo Sonnet (`.claude/settings.json`; si la sesión abrió en otro, `/model sonnet`). Subagentes en `.claude/agents/`
  (explorador=Haiku, desarrollador/revisor=Sonnet, arquitecto=Opus solo bajo petición).
- Hooks: `scripts/setup-tools.sh` instala deps del proyecto solo si faltan y RTK (comprime salidas Bash); el hook Stop registra consumo en
  `.cache/usage.csv` (copiar a `metrics/` al cerrar).
- Skills bajo demanda: `context7-docs` (docs de librerías), `verification-before-completion` antes de afirmar que algo funciona.
- Entorno cloud: hosts de red permitidos en el entorno `platinus-bacheo`; GitHub vía `gh api` (REST).
