# HANDOFF — última sesión

**Agente:** Claude Code · **Fecha:** 2026-12-01 · **Rama:** `claude/platinus-repo-optimization-j69fsp`

## Qué se realizó
- Etapa 1 (motor) y base de Etapa 2 (API + web) funcionando con datos reales de OSM.
- Motor `platinus/`: identificación por nombre, sentidos, cruces inicio/fin, ancho por segmento (OSM `lanes` × carril NOM-004),
  superficie sin doble conteo, materiales, exclusiones OSM, segmentación 100/500 m, export CSV/XLSX/GeoJSON, CLI.
- API FastAPI `platinus/api.py` + web Leaflet `web/` (mapa, lote ≤50, edición de anchos, comparación, proyectos en navegador).
- Enrutamiento de modelos (`.claude/agents/`), registro de consumo (`metrics/usage.csv`), CI (`.github/workflows/ci.yml`), Dockerfile.
- Issues: #2, #3 (Codex), #4, #5 (ChatGPT; #5 integrado parcialmente en `config.py`).

## Cómo ejecutar
`pip install -e ".[dev]"` · `python3 -m platinus "Bulevar Solidaridad"` · `uvicorn platinus.api:app` → http://localhost:8000

## Qué falta
- Validación con mediciones reales (docs/VALIDACION.md) — sin ella no hay precisión demostrada.
- KML (#3), presupuesto (#2) → integrar PRs de Codex tras revisión.
- Publicación (hosting), ortofotos + segmentación (Etapa 3), historial en servidor.

## Errores / limitaciones conocidos
- Ancho = supuesto (100 % confianza "baja" en Solidaridad: OSM sin `width`). Rango de sensibilidad ±~13 %.
- Espejos Overpass lentos desde la nube; consultas con caché en `.cache/overpass/` y límites de tiempo.
- `surface=paved`/ausente → "material no confirmado" (no se suma al neto).

## Siguiente IA debe
1. Revisar PRs de Codex (#2, #3) con el agente `revisor` e integrar.
2. Diseñar protocolo de validación con mediciones de ortofoto (Etapa 3) y calibrar ancho por clase de vía.
