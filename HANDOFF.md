# HANDOFF — última sesión

**Agente:** Codex · **Fecha:** 2026-12-01 · **Base:** `main`

## Qué se realizó
- #98. Propuesta independiente en `docs/research/propuesta-codex.md`.
- PoC de video propio calibrado, vista cenital, candidatos de borde y controles sobre eje OSM con GPX.
- Guía de captura, calibración y uso en `docs/VIDEO.md`.

## Qué falta
- Revisar el PR y probar con video de un tramo con anchos independientes.
- Validar exactitud con referencia humana o de campo. El ensayo con puntos
  derivados de la ortofoto del Periférico Sur mide concordancia con esa imagen.

## Errores / limitaciones
- El PoC presupone calzada localmente plana, orientación fija y video de frecuencia constante.
- El detector geométrico puede confundir marcas, sombras y bordes. Revisar cada control.

## Siguiente IA debe
Revisar los controles obtenidos en campo y contrastar la propuesta con las de Claude y ChatGPT.
