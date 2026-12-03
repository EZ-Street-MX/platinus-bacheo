# Auditoría de las 51 vías prioritarias (v7)

Generado por `scripts/auditoria_51.py` (re-ejecutable, solo lectura). Umbrales heurísticos de cribado. Detalle: `docs/evaluacion/auditoria_51.csv`.

Vías en `rango_m2_v7.csv`: 51; JSON auditados: 51.
Cuadre: Σ inferior CSV = 4,307,646 vs Σ rango_neta[0] JSON = 4,309,101; Σ incierto CSV = 1,225,824 vs Σ no_confirmado JSON = 1,225,825.
Vías sin referencia OSM independiente de longitud (sin alternativas del mismo nombre): 51 de 51.
Traslape geométrico entre pares (≥ 100 m²): Σ = 87,855 m² (cota de doble conteo si ambas vías lo cuentan).

| anomalía | n |
|---|---|
| traslape_geometrico | 171 |
| way_compartida | 7 |
| rango_csv_vs_json_inferior | 1 |

Notas: longitud de referencia = alternativas OSM del mismo nombre si existen; si no, no hay referencia (no se usa el propio motor). Traslapes pequeños (mediana ~260 m²) son cruces; revisar los > 1000 m².
m²-km por tramo = area_m2/longitud_m·1000 (el ancho incluye todos los carriles del sentido).
