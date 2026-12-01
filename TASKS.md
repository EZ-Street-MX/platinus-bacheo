# TASKS â€” por prioridad

Leyenda: `[ ]` libre Â· `[~] (agente, fecha)` en curso Â· `[x]` hecho Â· `#n` = issue de GitHub

## Etapa 1 â€” Motor (OSM + ancho por segmento)
- [x] E1-0 Arquitectura y metodologÃ­a (`docs/DECISIONS.md` #7â€“10, `docs/METODOLOGIA.md`)
- [x] E1-1 Motor `platinus/`: identificaciÃ³n, trayectoria, sentidos, cruces, anchos, superficie, segmentaciÃ³n, CLI, pruebas
- [x] E1-2 ExportaciÃ³n KML â€” #3 (codex, integrado)
- [~] (chatgpt) E1-3 Anchos normativos con citas â€” #5
- [ ] E1-4 ValidaciÃ³n inicial Solidaridad: mediciÃ³n manual de secciones de referencia â†’ `docs/VALIDACION.md`

- [x] (codex #7, integrado) E1-5 **Ãndice local de vialidades**: descarga Ãºnica (semanal) de todas las vÃ­as con nombre de la mancha urbana â†’ bÃºsquedas instantÃ¡neas sin depender de Overpass en cada consulta (los espejos tardan 3â€“5 min/consulta desde la nube)

## Etapa 2 â€” AplicaciÃ³n web
- [x] (claude, 2026-12-01) E1-6 Entorno local Windows: lanzador Docker, pruebas en Docker, sincronización con GitHub
- [x] (claude, 2026-12-01) E1-6 Entorno local Windows: lanzador Docker, pruebas en Docker, sincronización con GitHub
## Etapa 2 — Aplicación web
- [x] E2-1 API FastAPI (`/api/search`, `/api/analyze`, `/api/export`)
- [x] E2-2 Frontend Leaflet: buscador, lote â‰¤50, mapa satelital/cartogrÃ¡fico, polÃ­gono azul, inicio/fin, tabla de segmentos
- [~] (claude) E2-3 Correcciones manuales de ancho (hecho) / lÃ­mites y agregar-eliminar superficies (pendiente) + comparaciÃ³n automÃ¡tico vs corregido
- [~] E2-4 ExportaciÃ³n Excel/CSV/GeoJSON/KML en mÃ³dulo (hecho); botÃ³n KML en UI por verificar
- [~] (claude) E2-5 PublicaciÃ³n: Dockerfile multi-etapa con Ã­ndice local, probado localmente; falta cuenta del usuario (Hugging Face Spaces, ver `docs/PUBLICACION.md`)

## Etapa 3 â€” MediciÃ³n por visiÃ³n computacional (PRIORIDAD) â€” contratos: `docs/CONTRATOS_IA.md`
- [x] E3-A Base cartogrÃ¡fica local â€” #7 (codex)
- [x] E3-B E/S de ortofotos y teselado â€” #8 (claude)
- [x] E3-C MÃ¡scaras â†’ polÃ­gonos, dedupe â€” #9 (claude)
- [x] E3-D Web/API/Excel de mediciÃ³n IA â€” #10 (codex)
- [x] E3-E Segmentador base clÃ¡sico + orquestador `medicion.py` (pruebas sintÃ©ticas; espera #8/#9 para prueba integral)
- [~] (chatgpt) E3-F Modelos/datasets con licencia â€” #11 Â· RevisiÃ³n y protocolo de validaciÃ³n â€” #12 Â· Fuentes abiertas / solicitud IMPLAN â€” #4
- [x] E3-G Infraestructura de modelo ONNX â€” #27 (codex; piloto IoU vialidad = 0, no Ãºtil aÃºn)
- [x] E3-G2 Modelo ONNX preentrenado â€” #34 (codex; IoU vialidad 0.316 vs clÃ¡sico 0.189 en Chicago/BogotÃ¡; no distingue asfalto/concreto)
- [x] E3-I Herramienta web de anotaciÃ³n de referencia â€” #28 (codex)
- [x] E3-J Exclusiones desde Ã­ndice local â€” #29 (codex; Solidaridad 47 mÂ², Navarrete 5 mÂ²)
- [~] (codex, 2026-12-01; #27, P1; PR listo) E3-G Modelo de segmentaciÃ³n entrenado ONNX
- [~] (codex #28, P1) E3-I Herramienta web de anotaciÃ³n de referencia
- [x] E2-6 Lotes en paralelo con progreso â€” #30 (codex)
- [~] E3-H ValidaciÃ³n: herramienta `platinus/validacion.py` lista; faltan datos de referencia (ortofoto + mediciones)
- **BLOQUEO:** ortofoto de alta resoluciÃ³n con licencia (ver #4); sin ella el motor se prueba con rÃ¡sters sintÃ©ticos.

## Etapa 4 â€” Bacheo y proyectos
- [x] E4-1 Calculadora de bacheo y presupuesto â€” #2 (codex)
- [x] E4-UI Pantalla de presupuesto y programa de bacheo â€” #21 (codex, integrado)
- [~] (codex #25) E4-2 Guardado de proyectos e historial
- [~] (codex #25) E4-3 Reporte PDF
- [x] E4-1 Calculadora de bacheo y presupuesto â€” #2 (codex, mÃ³dulo integrado; falta UI)
- [~] (codex, 2026-12-01; PR listo para revisiÃ³n) E4-UI #21 Pantalla de presupuesto y programa de bacheo
- [~] (codex, 2026-12-01; #25, PR listo para revisiÃ³n) E4-2 Guardado de proyectos e historial
- [~] (codex, 2026-12-01; #25, PR listo para revisiÃ³n) E4-3 Reportes

## Cola Codex (ronda 3)
- [~] (codex, 2026-12-01; #42, P1; PR listo) EdiciÃ³n manual de superficies, lÃ­mites y tramo manual (caso Kino)
- [x] (claude, 2026-12-01; #43; PR abierto) Ortofotos multi-tesela (VRT/ZIP); UI de carga múltiple hecha
- [~] (codex, 2026-12-01; #44, P2; PR listo) Pruebas e2e Playwright en CI
- [x] Despliegue con contraseÃ±a y persistencia â€” #45 (claude)
- [~] (codex, 2026-12-01; #46, P3; PR listo) CachÃ© de mediciones y auditorÃ­a mÃ³vil/accesibilidad

## Mantenimiento
- [ ] P-OPT RevisiÃ³n mensual de herramientas de optimizaciÃ³n (prÃ³xima: 2027-01)


- [~] (codex, 2026-12-01; #67) Banco sintético de oclusiones listo para revisión.
- [~] (codex, 2026-12-01; #68) Mapa y exportaciones de evidencia contextual listos para revisión.
- [~] (codex, 2026-12-01; #69) Co-registro multitemporal y recuperación por fecha listos para revisión.

- [~] (codex, 2026-12-01; #83) Corrida del catálogo completo y tablero, PR listo.
- [~] (codex, 2026-12-01; #82) Planificador de levantamiento y conversión ODM listos para revisión.
- [~] (codex, 2026-12-01; #84) Evidencia de superficie a nivel de calle, PR listo.

- [~] (codex, 2026-12-01; #98, P1) Propuesta independiente y medición experimental con video, PR listo para revisión.
