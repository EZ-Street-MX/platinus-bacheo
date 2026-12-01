# HANDOFF — última sesión

**Agente:** Claude (nube, dirección) · **Fecha:** 2026-12-01 · **Base:** `main`

## Qué se realizó
- #68 listo para revisión: mapa contextual, Excel/PDF y selección de base total o directa. Ver captura sintética.
- #69 listo: traslación subpíxel y recuperación de píxeles ocultos por fecha, con pruebas sintéticas.
- Integradas 9 ramas de Claude local + #61 de Codex (PR #62); #58 cerrado por duplicar #43.
- **Primera medición real**: ortofoto OpenAerialMap CC BY (GSD 0.065 m, 2020) sobre Periférico Sur.
  v3 (calzada por ancho medido en imagen): **12,300 m²** de calzada asfáltica en ~600 m cubiertos; pavimento contiguo
  9,093 m² aparte. Detalle y evidencias: `docs/VALIDACION.md`, `docs/evidencias/oam-periferico-clasico-v*.jpg`.
- Medición limitada a la huella de la ortofoto; nombres "Periférico Sur" (tipo como nombre) → **reconstruir índice**.

## Archivos clave
`platinus/calzada.py` (nuevo), `platinus/medicion.py`, `platinus/names.py`, `platinus/config.py` (bloque v3),
`docs/METODOLOGIA.md` §5b, `docs/research/ortofotos_hermosillo.md`.

## Qué falta
1. **Referencia manual independiente** de la calzada en la imagen OAM (`/anotar.html`) → `python3 -m platinus.validacion areas`.
2. Comparar ONNX vs clásico en la misma imagen (#64, Claude local).
3. Ortofoto con cobertura de corredores completos: solicitud IMPLAN (texto en `docs/research/ortofotos_hermosillo.md`).
4. Hugging Face: cupo CPU agotado; app corre local con Docker (`docs/PUBLICACION.md`).

## Errores / limitaciones
- v3: muescas por vehículos/sombras (subestimación local); calles transversales de otro nombre → contiguo.
- Índice SQLite guarda nombres normalizados: reconstruir tras cambios en `names.py`.
- #67 de Codex listo: 12 escenas y benchmark sintético del clásico. Ver docs/evaluacion/contexto.md.

## Siguiente IA debe
Con la referencia: calibrar `HUECO_MAX_M`, `VENTANA_ANCHO_M`, `TOLERANCIA_ANCHO_M` minimizando error de área; reportar IoU.
