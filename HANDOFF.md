# HANDOFF — última sesión

**Agente:** Claude Code · **Fecha:** 2026-12-01 · **Rama:** `claude/platinus-repo-optimization-j69fsp`

## Qué se realizó
- Etapa 1 (motor) y base de Etapa 2 (API + web) funcionando con datos reales de OSM.
- Motor `platinus/`: identificación por nombre, sentidos, cruces inicio/fin, ancho por segmento (OSM `lanes` × carril NOM-004),
  superficie sin doble conteo, materiales, exclusiones OSM, segmentación 100/500 m, export CSV/XLSX/GeoJSON, CLI.
- API FastAPI `platinus/api.py` + web Leaflet `web/` (mapa, lote ≤50, edición de anchos, comparación, proyectos en navegador).
- Enrutamiento de modelos (`.claude/agents/`), registro de consumo (`metrics/usage.csv`), CI (`.github/workflows/ci.yml`), Dockerfile.
- Issues: #2, #3 (Codex), #4, #5 (ChatGPT; #5 integrado parcialmente en `config.py`).
- #3: `platinus.kml.to_kml` exporta análisis a KML 2.2. Pruebas específicas: 2 pasaron; Ruff limpio.

## Resultados reales (OSM, 2026-12-01; anchos = supuesto NOM-004, sin validar)
| Vialidad (nombre OSM) | Corredor m | Neta asfalto m² | No confirmado m² | Concreto m² |
|---|---|---|---|---|
| Boulevard Solidaridad | 20,053 | 501,112 | 16,209 | 0 |
| Boulevard Luis Donaldo Colosio Murrieta | 9,802 | 13,666 | 10,045 | 154,132 |
| Navarrete (+ Boulevard Juan Navarrete) | 5,915 | 0 | 73,334 | 0 |
| Boulevard José María Morelos Norte | 5,415 | 59,742 | 75,222 | 0 |
| Abelardo L Rodriguez (3 variantes) | 1,856 | 34,070 | 193 | 0 |
| Boulevard Jesús García Morales | 5,951 | 0 | 109,678 | 0 |
| Agustín de Vildósola | 3,214 | 45,903 | 0 | 0 |
| Boulevard Doctor Antonio Quiroga | 15,196 | 89,176 | 172,578 | 28,365 |
| Bulevard Eusebio Kino | 1,810 (solo un sentido en OSM: incompleto) | 0 | 0 | 22,442 |
"No confirmado" = OSM sin `surface=asphalt`; requiere ortofoto o confirmación de la empresa.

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

## Etapa 3 (visión computacional) — estado
- Contratos: `docs/CONTRATOS_IA.md`. Hecho (Claude): `segmentacion.py` (clásico, sin pesos), `medicion.py`.
- Asignado a Codex: #7 índice local, #8 raster, #9 vectorizar, #10 web/Excel IA (activables con `@codex` cuando exista su entorno).
- ChatGPT: #4 fuentes/solicitud IMPLAN, #11 modelos con licencia, #12 revisión y protocolo de validación.
- Sin ortofoto con licencia no hay medición real: solo pruebas sintéticas.

## Siguiente IA debe
0. Si el usuario llenó `docs/VALIDACION.md`: calibrar ancho de carril y reportar error por punto.
1. Revisar PRs de Codex (#2, #3) con el agente `revisor` e integrar.
2. Diseñar protocolo de validación con mediciones de ortofoto (Etapa 3) y calibrar ancho por clase de vía.
