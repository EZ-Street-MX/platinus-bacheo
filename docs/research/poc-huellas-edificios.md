# PoC alternativa 4: huellas de edificios (Overture) para derecho de vía

Fecha: 2026-12-01. Investigación, no producción. Scripts: `scripts/poc/poc4.py` (transectos) y `scripts/poc/an4.py` (comparación OAM).

## Datos
- Overture Maps release 2026-11-18.0, tema buildings/type=building, recortado al bbox de `BBOX_CIUDAD` -> `data/poc/overture_buildings.parquet` (47 MB, **395 470 edificios**; fuera de git).
- DuckDB falló: no puede instalar la extensión httpfs (extensions.duckdb.org no está permitido en el proxy). Se usó pyarrow con S3 anónimo (host overturemaps permitido), filtrando por columnas `bbox`. Resultado equivalente; 105 s.
- Se descartaron huellas <25 m2 (cobertizos/ruido). Cada cifra proviene de Overture (ODbL/CC BY, fuentes mezcladas: Microsoft/Google/OSM).

## Método
Eje OSM de `corridor.identificar`; eje de transectos = punto medio entre la calzada A->B y la B->A más cercana (<60 m) o la línea única; transecto perpendicular cada 10 m, hasta 80 m por lado; distancia eje -> primera huella intersectada = distancia a fachada; DdV = izq + der (solo si hay fachada en ambos lados). Cambio persistente = mediana de 15 estaciones (150 m) siguientes vs 150 m anteriores difiere >=5 m.

## Resultados
| | Periférico Sur (tramo OAM, 1.5 km) | Bulevar Solidaridad (20 km) |
|---|---|---|
| Estaciones (10 m) | 147 | 2003 |
| Fachada ambos lados | 41.5 % | 36.4 % |
| Fachada un solo lado | 49.0 % | 30.8 % |
| Ninguna | 9.5 % | 32.8 % |
| DdV mediano (p10-p90) | 69.0 m (43-99) | 66.2 m (44-101) |
| Cambios persistentes >=5 m | 2 | 3 |

Solidaridad por tramos de 2 km (DdV mediano, % con ambos lados): 62 m/61 %, 75/45 %, 82/34 %, 51/66 %, 64/54 %, 70/4 %, km 12-16 sin ningún dato de ambos lados (0 %), 72/43 %, 71/58 %. Los tramos de 12-16 km son periurbanos/despoblados: no hay edificios que sirvan de referencia.

## Comparación con la calzada medida en OAM (Periférico Sur)
- Calzada por estación = distancia entre bordes extremos de las vías no-enlace (OAM v51, `bordes_calzada`, incluye bordes "incierto"): 53/147 estaciones medibles, 25 comparables con DdV.
- Calzada mediana 31.3 m vs DdV mediano 54.4 m -> **relación calzada/DdV mediana 0.54 (p10 0.26, p90 0.73)**; DdV - calzada = 26.5 m con desviación 23.5 m (muy dispersa).
- Correlación de niveles r = 0.03; correlación de cambios a 100 m r = -0.05 (n = 12). Cambios detectados: calzada 2, DdV 1; no coinciden de forma demostrable.
- Muestra pequeña (25 estaciones, un solo tramo, ancho de imagen con bordes mayormente "incierto"): conclusiones indicativas, no estadísticas.

## Veredicto honesto
- **Como cota superior**: técnicamente válida (DdV > calzada siempre), pero tan holgada (media 2x la calzada; 40-120 m) que no acota útilmente: un error de +26 m con dispersión de 23 m. No sirve para el cálculo de m2.
- **Para detectar cambios de ancho**: no en esta prueba. Correlación nula; la primera fachada refleja retranqueos, estacionamientos y lotes vacíos, no el derecho de vía. Solo ~40 % de estaciones tienen fachadas a ambos lados y 0 % en tramos periurbanos.
- **Utilidad residual**: solo marcador cualitativo de contexto (¿hay desarrollo a cada lado?) y de zonas sin referencia; no sustituye medición en imagen. Recomendación: descartar como estimador de ancho; no invertir más salvo para priorizar zonas.
- Limitaciones: no se validó contra DdV oficial (no disponible); un solo tramo de imagen; heurística de eje en curvas/glorietas sin refinar.
