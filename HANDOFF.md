# HANDOFF — última sesión

**Agente:** Claude (nube, dirección) · **Fecha:** 2026-12-01 · **Base:** `main`

## Qué se realizó
- #83 listo para revisión: 5 216 vialidades del catálogo OSM y 17 con medición parcial. Ver docs/evaluacion/hermosillo-completo.md.
- **Medición contextual v5.1** (`docs/CONTEXTO_IA.md`, `platinus/contexto.py`): bordes de calzada por ancho robusto medido
  en imagen; clases disjuntas directo / inferido (sombra, vehículo, follaje) / excluido / incierto; caché con hash de código.
- Codex integró #67 banco sintético (`platinus/escenas.py`, `scripts/evaluar_contexto.py`), #68 mapa 4 colores y Excel/PDF,
  #69 co-registro multitemporal (`platinus/coregistro.py`, aún no conectado al motor).
- Banco (12 escenas): clásico −3.5 % / IoU 0.936 → contextual +0.3 % / IoU 0.982, FP inferido 0.
- Real OAM Periférico Sur: total 13,379 m² (directo 13,370, inferido 9), incierto 1,510 m². r05 vs referencia IA: IoU 0.727.
- Herramienta `scripts/referencia_visual.py`; referencia por IA = aproximada (±1–2 m), no válida para acreditar < 5 %.

## Qué falta
1. Referencia humana o de campo en la imagen OAM → `python3 -m platinus.validacion areas` (error real).
2. Conectar `coregistro.combinar_evidencia` en `contexto.py` cuando haya 2+ fechas.
3. Calibrar detectores con imágenes reales (huecos reales quedan en incierto); ONNX con aumentos (#64, Claude local).
4. Ortofoto con cobertura de bulevares completos (IMPLAN; texto en `docs/research/ortofotos_hermosillo.md`).

## Errores / limitaciones
- Índice SQLite guarda nombres normalizados: reconstruir tras cambios en `names.py`.
- Escena débil del banco: ensanche con estacionamiento (IoU 0.82).
- HF Spaces: cupo CPU agotado; uso local con Docker.

## Siguiente IA debe
Integrar multitemporal; con referencia humana calibrar `GAP_MAX_M`, `VENTANA_ANCHO_M`, `TOLERANCIA_ANCHO_M` y detectores.
