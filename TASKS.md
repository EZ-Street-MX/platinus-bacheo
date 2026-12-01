# TASKS — por prioridad

Leyenda: `[ ]` libre · `[~] (agente, fecha)` en curso · `[x]` hecho · `#n` = issue de GitHub

## Etapa 1 — Motor (OSM + ancho por segmento)
- [x] E1-0 Arquitectura y metodología (`docs/DECISIONS.md` #7–10, `docs/METODOLOGIA.md`)
- [x] E1-1 Motor `platinus/`: identificación, trayectoria, sentidos, cruces, anchos, superficie, segmentación, CLI, pruebas
- [x] (codex, 2026-12-01) E1-2 Exportación KML — #3 (módulo y pruebas, pendiente de integración)
- [~] (chatgpt) E1-3 Anchos normativos con citas — #5
- [ ] E1-4 Validación inicial Solidaridad: medición manual de secciones de referencia → `docs/VALIDACION.md`

- [~] (codex, 2026-12-01; PR listo para revisión) E1-5 **Índice local de vialidades**: descarga única (semanal) de todas las vías con nombre de la mancha urbana → búsquedas instantáneas sin depender de Overpass en cada consulta (los espejos tardan 3–5 min/consulta desde la nube)

## Etapa 2 — Aplicación web
- [x] E2-1 API FastAPI (`/api/search`, `/api/analyze`, `/api/export`)
- [x] E2-2 Frontend Leaflet: buscador, lote ≤50, mapa satelital/cartográfico, polígono azul, inicio/fin, tabla de segmentos
- [~] (claude) E2-3 Correcciones manuales de ancho (hecho) / límites y agregar-eliminar superficies (pendiente) + comparación automático vs corregido
- [~] E2-4 Exportación Excel/CSV/GeoJSON (hecho), KML (#3)
- [ ] E2-5 Publicación (Docker, hosting gratuito)

## Etapa 3 — Medición por visión computacional (PRIORIDAD) — contratos: `docs/CONTRATOS_IA.md`
- [~] (codex, 2026-12-01; PR listo para revisión) E3-A Base cartográfica local — #7
- [x] E3-B E/S de ortofotos y teselado — #8 (claude)
- [x] E3-C Máscaras → polígonos, dedupe — #9 (claude)
- [~] (codex, 2026-12-01) E3-D Web/API/Excel de medición IA — #10, implementado; revisión pendiente
- [x] E3-E Segmentador base clásico + orquestador `medicion.py` (pruebas sintéticas; espera #8/#9 para prueba integral)
- [~] (chatgpt) E3-F Modelos/datasets con licencia — #11 · Revisión y protocolo de validación — #12 · Fuentes abiertas / solicitud IMPLAN — #4
- [ ] E3-G Ajuste fino de modelo entrenado (SegFormer/U-Net, ONNX CPU) con etiquetas locales (depende #11 + ortofoto)
- [ ] E3-H Validación con polígonos de referencia y campo → `docs/VALIDACION.md`
- **BLOQUEO 2:** Codex requiere entorno en chatgpt.com/codex (acción del usuario); luego Claude activa #7–#10 con `@codex`.
- **BLOQUEO:** ortofoto de alta resolución con licencia (ver #4); sin ella el motor se prueba con rásters sintéticos.
- [~] (chatgpt) E3-1 Fuentes de ortofotos y licencias — #4
- [ ] E3-2 Pipeline de teselas + segmentación (asfalto/concreto/camellón) y validación

## Etapa 4 — Bacheo y proyectos
- [x] E4-1 Calculadora de bacheo y presupuesto — #2 (implementada; pendiente de integración)
- [ ] E4-2 Guardado de proyectos e historial
- [ ] E4-3 Reportes

## Mantenimiento
- [ ] P-OPT Revisión mensual de herramientas de optimización (próxima: 2027-01)
