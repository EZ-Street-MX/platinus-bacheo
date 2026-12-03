# Auditoría de resultados de ciudad (v7)

Generado por `scripts/auditoria_ciudad.py` (re-ejecutable). Umbrales heurísticos de cribado, no mediciones.
Archivos leídos: nombradas=75, sin nombre=575. Detalle: `docs/evaluacion/auditoria_ciudad.csv`.

Total m² (neta+no confirmado) leído: nombradas=7,288,106; sin nombre=2,233,366; doble conteo estimado (grupos sin nombre con ways ya en nombradas)=6,080.

## Anomalías por tipo

| anomalía | n |
|---|---|
| longitud_cero | 438 |
| error_proceso | 38 |
| m2_km_fuera_rango | 25 |
| incierto_gt_80 | 22 |
| ancho_fuera_3_60m | 2 |
| duplicado_con_nombrada | 2 |

## m²/km mediana por clase

| clase | n | mediana | rango esperado |
|---|---|---|---|
| (nombrada) | 74 | 20293 | (3000, 60000) |
| motorway_link | 10 | 15525 | (3000, 20000) |
| primary | 7 | 13922 | (5000, 40000) |
| primary_link | 188 | 15774 | (3000, 20000) |
| secondary | 32 | 14236 | (4000, 30000) |
| secondary_link | 74 | 14854 | (3000, 20000) |
| tertiary | 73 | 17950 | (3500, 25000) |
| tertiary_link | 81 | 18234 | (3000, 20000) |
| trunk | 8 | 16602 | (6000, 50000) |
| trunk_link | 76 | 14153 | (3000, 20000) |
| unclassified | 26 | 6914 | (3000, 20000) |

## Notas
- ancho efectivo = (neta + no confirmado) / longitud; incierto % = incierto / suma de categorías.
- Duplicados por `via_osm_id`/`way_ids` (no geométrico); la clase de nombradas no está en el JSON.
