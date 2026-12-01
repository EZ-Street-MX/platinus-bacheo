# HANDOFF — última sesión

**Agente:** Codex · **Fecha:** 2026-12-01 · **Rama:** `codex/presupuesto-web`

## Qué se realizó
- Integrados PRs de Codex: #18 índice local (#7), #19 medición por ortofoto en API/mapa/Excel (#10), #17 presupuesto (#2), #16 KML (#3).
- Etapa 3 completa en código: `indice.py` → `corridor.py` → `raster.py` → `segmentacion.py` (clásico 0.1) → `vectorizar.py` → `medicion.py` → API `/api/ortofotos`, `/api/medir` → capas por clase en web → hoja Excel "Medición IA".
- #21 implementado: API, pantalla, guardado de parámetros y hoja Excel. 47 pruebas específicas, Ruff y Playwright pasaron; Playwright verificó la descarga KML. Captura: `docs/evidencias/presupuesto.png`.
- Índice local construido con extracto OSM Sonora (18,277 vías, 5 s): lote de 9 bulevares en 3.8 s (antes >28 min con Overpass).
- Dockerfile multi-etapa probado (índice dentro de la imagen); guía `docs/PUBLICACION.md`.

- Integrados también: #23 pantalla de presupuesto (Codex) y `platinus/validacion.py` (IoU, error de área, anchos, bootstrap).
- Borrador de solicitud a IMPLAN listo en issue #4 (no enviado; requiere autorización del usuario).

## Archivos clave
`platinus/{indice,raster,segmentacion,vectorizar,medicion,budget,kml}.py`, `platinus/api.py`, `web/`, `scripts/build_index.py`,
`docs/CONTRATOS_IA.md`, `docs/evidencias/medicion-ia.png` (ortofoto **sintética**).

## Cómo ejecutar
`pip install -e ".[dev]"` · índice: `python -m scripts.build_index --pbf sonora-latest.osm.pbf` (osmium) ·
`uvicorn platinus.api:app` → http://localhost:8000 · CLI: `python3 -m platinus "Bulevar Solidaridad"`.

## Qué falta
- **Ortofoto real con licencia** (bloqueo principal, #4). Sin ella no hay medición real ni margen de error.
- Validación (`docs/VALIDACION.md`, protocolo #12); modelo entrenado (E3-G, depende #11 + ortofoto).
- Revisar e integrar la interfaz de presupuesto (#21); publicar en Hugging Face Spaces (requiere cuenta del usuario).

## Errores / limitaciones
- Segmentador clásico: confunde asfalto envejecido/concreto; no detecta banqueta/camellón sin vegetación; solo probado en sintético.
- Índice local: `data/indice_hermosillo.sqlite` no versionado; construir en cada entorno (5.8 s con PBF local).
- La mención `@codex` en GitHub no se activó; Codex se usó desde chatgpt.com/codex.

## Siguiente IA debe
1. Con ortofoto: `POST /api/ortofotos` + `/api/medir` en Solidaridad; comparar con `docs/VALIDACION.md`.
2. Revisar el PR del #21, que invoca `platinus.budget` desde la API.
