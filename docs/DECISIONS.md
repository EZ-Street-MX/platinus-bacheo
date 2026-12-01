# Registro de decisiones (ADR breve)

| # | Fecha | Decisión | Motivo | Agente |
|---|-------|----------|--------|--------|
| 1 | 2026-12-01 | RTK edición OSS (Apache-2.0), compilada desde tag fijado vía cargo | Descargas de GitHub Releases bloqueadas en la red cloud; evitar motor BUSL | claude |
| 2 | 2026-12-01 | Context7 vía CLI `ctx7` + caché (`scripts/docs.sh`), sin MCP | Cero tokens de definiciones de herramientas, caché local, usable por Codex/ChatGPT | claude |
| 3 | 2026-12-01 | Context Mode no instalado | Requiere Node ≥24.15 (entorno: 22), redundante con RTK, licencia Elastic-2.0 | claude |
| 4 | 2026-12-01 | Superpowers: solo 3 skills copiadas (debugging, TDD, verificación), sin plugin | El plugin inyecta contexto en cada sesión y promueve subagentes | claude |
| 5 | 2026-12-01 | Anthropic Skills: solo `frontend-design` y `webapp-testing` copiadas | El resto ya está disponible o no aplica | claude |
| 6 | 2026-12-01 | CRS de cálculo EPSG:32612 | Hermosillo está en UTM zona 12N | claude |
