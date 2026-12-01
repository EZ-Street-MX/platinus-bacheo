# TASKS

Leyenda: `[ ]` libre · `[~] (agente, fecha)` en curso · `[x]` hecho · `#n` issue. Historial completo: git log y PRs.

## Prioridad 1 — medición automática con imágenes INEGI 1 m
- [ ] `platinus/fuente_inegi.py`: catálogo por rejilla de puntos, descarga, BIL→GeoTIFF, registro (método: `docs/research/inegi-ortofotos.md`)
- [ ] Integrar INEGI al vigía y a `unificada` (prioridad menor GSD/más reciente; advertencia de fecha > 5 años)
- [ ] Medir Solidaridad, Periférico Sur y el resto de bulevares con INEGI; documentar en `docs/VALIDACION.md`
- [ ] Detectar automáticamente obras posteriores a 2010 (comparar INEGI vs OSM/OAM; marcar incierto)

## Prioridad 2 — validación y calibración
- [ ] Referencia independiente (campo o trazado humano) para medir error real — bloqueado por condición de cero trabajo manual
- [ ] Recalibrar intervalo del estimado con cada tramo medido (`unificada.calibrar_estimado`)
- [~] (chatgpt) Revisión independiente y protocolo de validación — #12
- [~] (claude-local) Ortofotos/fuentes desde la computadora del usuario — #81, #95; ONNX vs clásico — #64

## Investigación abierta
- [~] Mesa de diseño entre agentes — #112 (ChatGPT #114)

## En pausa (decisión del usuario: sin funciones secundarias)
- KML de puntos de control #91 · UI de 3 modos #92 · guía de anchos OSM #93

## Mantenimiento
- [ ] Revisión mensual de herramientas de optimización (próxima 2027-01)

- [~] (codex, 2026-12-01; #118, P1) Incertidumbre por falta de evidencia en imagen histórica, PR para revisión.

- [~] (codex, 2026-12-01; #119, P1) Lote reproducible de medición histórica INEGI, corrida real en curso.
