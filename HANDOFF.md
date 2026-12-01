# HANDOFF — última sesión

**Agente:** Codex · **Fecha:** 2026-12-01 · **Rama:** `codex/lotes-paralelos`

## Qué se realizó
- #34 listo para revisión: transferencia ResNet-18, IoU vialidad 0,3158; pavimento 0,3106. Métricas, datos y reproducción en docs/MODELO.md. El clásico sigue como predeterminado.
- #30 listo para revisión: lotes con progreso, cancelación y deduplicación final. Nueve vialidades: 4,03 s secuencial, 4,59 s en frío y 3,58–3,70 s con procesos ya iniciados.
- #29 listo para revisión: el índice guarda 698 exclusiones OSM; reconstrucción Sonora 6,49 s, nueve vialidades en 4,04 s sin red. Ver el PR para áreas por vialidad.
- #27 listo para revisión. Inferencia ONNX en CPU, entrenamiento y evaluación reproducibles; piloto Aachen con IoU vialidad 0. Ver docs/MODELO.md. 31 pruebas específicas.
- #28 listo para revisión: anotación de ortofotos con teselas locales, CRUD y GeoJSON para validación y entrenamiento. Captura sintética en docs/evidencias/anotar.png.
- Integrados PRs de Codex: #18 índice local (#7), #19 medición por ortofoto en API/mapa/Excel (#10), #17 presupuesto (#2), #16 KML (#3).
- Etapa 3 completa en código: `indice.py` → `corridor.py` → `raster.py` → `segmentacion.py` (clásico 0.1) → `vectorizar.py` → `medicion.py` → API `/api/ortofotos`, `/api/medir` → capas por clase en web → hoja Excel "Medición IA".
- #21 integrado en main. #25 listo para revisión: proyectos SQLite, versiones comparables, restauración y PDF. Pasaron 52 pruebas específicas, Ruff y Playwright; captura sintética en `docs/evidencias/proyectos.png`.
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
- Revisar e integrar #25; publicar en Hugging Face Spaces (requiere cuenta del usuario).

## Errores / limitaciones
- Cola temporal en memoria por servidor. Despliegue con un proceso ASGI; el lote se pierde al reiniciar.
- Segmentador clásico: confunde asfalto envejecido/concreto; no detecta banqueta/camellón sin vegetación; solo probado en sintético.
- Índice local: `data/indice_hermosillo.sqlite` no versionado; construir en cada entorno (5.8 s con PBF local).
- Los proyectos se guardan en `data/proyectos.sqlite` (12 MiB por versión). Todos los usuarios con acceso al servidor comparten esos proyectos; el directorio requiere un volumen persistente para conservarlos entre despliegues.

## Siguiente IA debe
1. Con ortofoto: `POST /api/ortofotos` + `/api/medir` en Solidaridad; comparar con `docs/VALIDACION.md`.
2. Revisar el PR de #25. Confirmar persistencia de `data/` y acceso restringido antes de usar datos de obra.
