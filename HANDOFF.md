# HANDOFF — última sesión

**Agente:** Claude (nube, dirección) · **Fecha:** 2026-12-01 · **Base:** `main`

## Condiciones del usuario (AGENTS.md)
Automatización completa (solo el nombre), sin trabajo manual ni pagos; incertidumbre explícita; sin funciones secundarias.

## Qué se realizó
- **Medición unificada por nombre** (`platinus/unificada.py`, `python -m platinus.unificada "<bulevar>"`, `/api/medir_auto`,
  `/api/medir_auto/{nombre}.kmz`): tramos con ortofoto abierta → medición IA v5.1 (medido/inferido/incierto); resto →
  estimado con intervalo empírico; sin doble conteo. KMZ por categorías para revisar en Google Earth.
- **Vigía de imágenes abiertas** (`platinus/vigia_imagenes.py`): OAM, Maxar Open Data, Satellogic EarthView; descarga y registra
  automáticamente imágenes ≤ 0.5 m con licencia abierta en `BBOX_CIUDAD`. Hoy solo existe la OAM del Periférico Sur.
- **Calibración** del estimado (`calibrar_estimado`): mejora sola con cada tramo medido; con < 3 tramos se conserva el factor
  semilla 1.98 como mínimo (conservador).
- PoC negativos documentados (huellas de edificios, Sentinel-2, INEGI WMS 6–7 m/px, EarthView sin cobertura, Esri/Google legal).

## Resultados reales
| Vialidad | medido | inferido | estimado | incierto | cobertura |
|---|---|---|---|---|---|
| Periférico Sur | 13,369 | 9 | 13,849 | 1,508 | 37.3 % |
| Bulevar Solidaridad | 0 | 0 | 501,062 (intervalo 436,409–994,171) | 16,210 | 0 % |

## Qué falta
- Imagen abierta submétrica de más tramos (el vigía la toma sola si se publica).
- Validación independiente (no hay referencia humana/campo); no se afirma < 5 %.

## Siguiente IA debe
Ejecutar el vigía periódicamente; con nuevos tramos medidos recalibrar; no agregar funciones secundarias.
