# TASKS

Leyenda: `[ ]` libre · `[~] (agente, fecha)` en curso · `[x]` hecho · `#n` issue. Historial completo: git log y PRs.

## Prioridad 1 — medición automática con imágenes INEGI 1 m
- [x] `platinus/fuente_inegi.py`: catálogo por rejilla de puntos, descarga, BIL→GeoTIFF, registro (método: `docs/research/inegi-ortofotos.md`)
- [x] Integrar INEGI al vigía y a `unificada` (prioridad menor GSD/más reciente; advertencia de fecha > 5 años)
- [x] Medir Solidaridad y Periférico Sur (HANDOFF) · [ ] resto de bulevares con INEGI; documentar en `docs/VALIDACION.md`
- [ ] Detectar obras posteriores a 2010 → Codex #118 · lotes → Codex #119 · referencia → ChatGPT #117
- [x] DECISIONS #25: cota saturada → incierto · [ ] parámetros px escalados por GSD

## Prioridad 2 — validación y calibración
- [ ] Referencia independiente (campo o trazado humano) para medir error real — bloqueado por condición de cero trabajo manual
- [~] (claude-local) Anchos GE01–GE30 con computer use + regla de Google Earth Pro (skill `medir-google-earth`; excepción AGENTS.md 5) → `docs/evaluacion/ge_captura.csv`, `scripts/evaluar_ge.py`
- [ ] (claude-local) Generar tramos GT: `python scripts/tramos_google_earth.py` con `data/` local → `ge_tramos*.csv/kml`; luego Claude traza áreas (`--tramos`)
- [ ] Recalibrar intervalo del estimado con cada tramo medido (`unificada.calibrar_estimado`)
- [~] (chatgpt) Revisión independiente y protocolo de validación — #12
- [~] (claude-local) Ortofotos/fuentes desde la computadora del usuario — #81, #95; ONNX vs clásico — #64

## Investigación abierta
- [~] Mesa de diseño entre agentes — #112 (ChatGPT #114)

## En pausa (decisión del usuario: sin funciones secundarias)
- KML de puntos de control #91 · UI de 3 modos #92 · guía de anchos OSM #93

## Mantenimiento
- [ ] Revisión mensual de herramientas de optimización (próxima 2027-01)

## Frentes en paralelo (2026-12-02) — PR de integración #131
- A integración/merge (Claude dirección) · B lote+tiempos #126 `claude/frente-b-lote` · C investigación #127 (ChatGPT; sin actividad en #117)
- D visión 1 m #128 `claude/frente-d-vision` · E validación #129 `claude/frente-e-validacion` · F rendimiento #130 (Claude)
- Operación normal sin LLM: verificado (`grep` sin clientes LLM en `platinus/`).

- [~] (codex, #139) Flujo de autoetiquetado y evaluación listo en borrador; faltan las hojas exactas del banco.
- [~] (codex, #147) Lint de scripts en CI, PR para revisión.
- [~] (codex, #145) Métricas de borde y área compartidas, PR para revisión.
- [~] (codex, #146) Filtrar estimaciones sin evidencia de calzada, PR para revisión.
- [~] (codex, 2026-12-03; #141) Exportación local de las capas de ciudad, PR para revisión.
