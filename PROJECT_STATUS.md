# PROJECT_STATUS

**Fase:** 1–2 — Motor y aplicación web inicial · **Actualizado:** 2026-12-01

## Hecho
- [x] Entorno optimizado: reglas (CLAUDE/AGENTS), skills, hooks, caché, protocolo multi-IA.
- [x] Herramientas: RTK (OSS), Context7 (CLI+caché), skills de Superpowers y Anthropic seleccionadas.

- [x] Entorno local Windows (Docker + pruebas en Docker + sync GitHub), 2026-12-01.

## En curso
- [ ] Revisar el job Playwright (#44).
- [ ] Revisar la caché y los cambios de accesibilidad móvil (#46).
- [ ] Revisar edición manual de superficies (#42).
- [ ] Revisar el modelo preentrenado (#34) y validar separación de materiales con datos locales.
- [ ] Revisar lotes en paralelo, progreso y deduplicación (#30).
- [ ] Revisar exclusiones locales del índice OSM (#29).
- [ ] Revisar integración ONNX (#27); el piloto Aachen queda para reproducibilidad.
- [ ] Revisar herramienta de anotación de referencia (#28).
- [x] Motor de cálculo con datos OSM reales (Solidaridad: ver HANDOFF)
- [x] API + interfaz web inicial
- [ ] Revisar el PR de proyectos, historial y PDF (#25).
- [ ] Validación con mediciones reales
- [ ] Revisar PR de interfaz de presupuesto (#21), ver resultados y captura en `HANDOFF.md`.
- [ ] Integración de módulos de Codex (#2, #3)
- [ ] Revisión del índice cartográfico local (#7); pruebas de SQLite, PBF sintético e integración con el motor ejecutadas.
- [ ] Revisión de API, mapa y Excel de medición por imagen (#10)
- [ ] Presupuesto de bacheo (#2) implementado en `codex/budget`; pendiente de revisión.

## Pendiente (alto nivel)
- Fase 1: búsqueda de vialidad por nombre (OSM/INEGI) y geometría del eje.
- Fase 2: estimación de anchos/carriles y polígono de rodamiento; exclusiones.
- Fase 3: imágenes aéreas + segmentación de superficie (asfalto vs concreto).
- Fase 4: interfaz (mapa + tabla + exportación) y validación de campo.

## Exportación KML (#3)
- Módulo `platinus/kml.py` y dos pruebas aprobadas; pendiente de revisión e integración por Claude.

## Riesgos
- Atributos OSM (`width`, `surface`, `lanes`) incompletos en Hermosillo → requieren validación.
- Disponibilidad/licencia de ortofotos submétricas recientes.
- Sin datos de campo no se puede afirmar precisión.

- #98 (Codex): PoC de video y propuesta independiente listos para revisión; validación sintética documentada en `docs/VIDEO.md`.
