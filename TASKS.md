# TASKS — por prioridad

Leyenda: `[ ]` libre · `[~] (agente, fecha)` en curso · `[x]` hecho · `#n` = issue de GitHub

## Etapa 1 — Motor (OSM + ancho por segmento)
- [x] E1-0 Arquitectura y metodología (`docs/DECISIONS.md` #7–10, `docs/METODOLOGIA.md`)
- [x] E1-1 Motor `platinus/`: identificación, trayectoria, sentidos, cruces, anchos, superficie, segmentación, CLI, pruebas
- [x] E1-2 Exportación KML — #3 (codex, integrado)
- [~] (chatgpt) E1-3 Anchos normativos con citas — #5
- [ ] E1-4 Validación inicial Solidaridad: medición manual de secciones de referencia → `docs/VALIDACION.md`

- [x] (codex #7, integrado) E1-5 **Índice local de vialidades**: descarga única (semanal) de todas las vías con nombre de la mancha urbana → búsquedas instantáneas sin depender de Overpass en cada consulta (los espejos tardan 3–5 min/consulta desde la nube)

- [x] (claude, 2026-12-01) E1-6 Entorno local Windows: lanzador Docker, pruebas en Docker, sincronización con GitHub

## Etapa 2 — Aplicación web
- [x] E2-1 API FastAPI (`/api/search`, `/api/analyze`, `/api/export`)
- [x] E2-2 Frontend Leaflet: buscador, lote ≤50, mapa satelital/cartográfico, polígono azul, inicio/fin, tabla de segmentos
- [~] (claude) E2-3 Correcciones manuales de ancho (hecho) / límites y agregar-eliminar superficies (pendiente) + comparación automático vs corregido
- [~] E2-4 Exportación Excel/CSV/GeoJSON/KML en módulo (hecho); botón KML en UI por verificar
- [~] (claude) E2-5 Publicación: Dockerfile multi-etapa con índice local, probado localmente; falta cuenta del usuario (Hugging Face Spaces, ver `docs/PUBLICACION.md`)

## Etapa 3 — Medición por visión computacional (PRIORIDAD) — contratos: `docs/CONTRATOS_IA.md`
- [x] E3-A Base cartográfica local — #7 (codex)
- [x] E3-B E/S de ortofotos y teselado — #8 (claude)
- [x] E3-C Máscaras → polígonos, dedupe — #9 (claude)
- [x] E3-D Web/API/Excel de medición IA — #10 (codex)
- [x] E3-E Segmentador base clásico + orquestador `medicion.py` (pruebas sintéticas; espera #8/#9 para prueba integral)
- [~] (chatgpt) E3-F Modelos/datasets con licencia — #11 · Revisión y protocolo de validación — #12 · Fuentes abiertas / solicitud IMPLAN — #4
- [x] E3-G Infraestructura de modelo ONNX — #27 (codex; piloto IoU vialidad = 0, no útil aún)
- [x] E3-G2 Modelo ONNX preentrenado — #34 (codex; IoU vialidad 0.316 vs clásico 0.189 en Chicago/Bogotá; no distingue asfalto/concreto)
- [x] E3-I Herramienta web de anotación de referencia — #28 (codex)
- [x] E3-J Exclusiones desde índice local — #29 (codex; Solidaridad 47 m², Navarrete 5 m²)
- [~] (codex, 2026-12-01; #27, P1; PR listo) E3-G Modelo de segmentación entrenado ONNX
- [~] (codex #28, P1) E3-I Herramienta web de anotación de referencia
- [x] E2-6 Lotes en paralelo con progreso — #30 (codex)
- [~] E3-H Validación: herramienta `platinus/validacion.py` lista; faltan datos de referencia (ortofoto + mediciones)
- **BLOQUEO:** ortofoto de alta resolución con licencia (ver #4); sin ella el motor se prueba con rásters sintéticos.

## Etapa 4 — Bacheo y proyectos
- [x] E4-1 Calculadora de bacheo y presupuesto — #2 (codex)
- [x] E4-UI Pantalla de presupuesto y programa de bacheo — #21 (codex, integrado)
- [~] (codex #25) E4-2 Guardado de proyectos e historial
- [~] (codex #25) E4-3 Reporte PDF
- [x] E4-1 Calculadora de bacheo y presupuesto — #2 (codex, módulo integrado; falta UI)
- [~] (codex, 2026-12-01; PR listo para revisión) E4-UI #21 Pantalla de presupuesto y programa de bacheo
- [~] (codex, 2026-12-01; #25, PR listo para revisión) E4-2 Guardado de proyectos e historial
- [~] (codex, 2026-12-01; #25, PR listo para revisión) E4-3 Reportes

## Cola Codex (ronda 3)
- [~] (codex, 2026-12-01; #42, P1; PR listo) Edición manual de superficies, límites y tramo manual (caso Kino)
- [~] (codex #43, P1) Ortofotos multi-tesela (VRT/ZIP)
- [~] (codex #44, P2) Pruebas e2e Playwright en CI
- [x] Despliegue con contraseña y persistencia — #45 (claude)
- [~] (codex #46, P3) Caché de mediciones y auditoría móvil/accesibilidad

## Mantenimiento
- [ ] P-OPT Revisión mensual de herramientas de optimización (próxima: 2027-01)
