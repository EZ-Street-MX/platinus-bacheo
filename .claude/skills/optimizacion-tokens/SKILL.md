---
name: optimizacion-tokens
description: Reglas para minimizar consumo de tokens y gestionar contexto (lectura selectiva, salidas cortas, caché, memoria del proyecto). Usar al iniciar una tarea grande, al explorar el repo o cuando el contexto crece.
---

# Optimización de tokens y contexto

- **Antes de explorar**: leer `HANDOFF.md` y `PROJECT_STATUS.md`; no repetir análisis ya registrados.
- Buscar con `rg`/Grep acotado (ruta + patrón) y leer rangos (`offset/limit`), nunca archivos enteros grandes ni el repo completo.
- Archivos > 500 líneas o datos (CSV, GeoJSON, JSON): resumir con script (`python -I`, `jq`, `wc`, `head`), no leerlos.
- Salidas de terminal: `| tail -20`, `-q`, `--quiet`, `2>&1 | grep -E 'error|FAIL'`. RTK comprime comandos automáticamente vía hook.
- Pruebas: ejecutar solo el test afectado (`pytest tests/x.py::test_y -q`).
- No pegar código completo en el chat: referenciar `ruta:línea`.
- Consultas externas: `scripts/cached_fetch.sh` y `scripts/docs.sh` (caché en `.cache/`).
- Subagentes: solo para búsquedas amplias cuyo detalle no se necesita; nunca en paralelo sin necesidad.
- Al terminar: actualizar `HANDOFF.md` (breve) y `PROJECT_STATUS.md`.
