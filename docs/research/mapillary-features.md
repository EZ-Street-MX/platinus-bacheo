# Mapillary map_features como tope físico 2023 por lado (panel, propuesta C)

Estado: CRITERIO FIJADO ANTES DE MIRAR RESULTADOS (commit previo a cualquier cifra). Mismo esquema que `mds-refutacion.md`.

## Datos
- API `graph.mapillary.com/map_features?bbox&fields=id,object_value,geometry,first_seen_at,last_seen_at`, celdas de 0.004° a lo
  largo de las 51 vías (buffer 40 m; subdivisión si llega al límite de 2000), caché en `data/mapillary/_features/` (fuera de git),
  reintentos con backoff ante 429/5xx. Licencia CC BY-SA 4.0, Mapillary y contribuyentes.
- Solo objetos con `last_seen_at` ≥ 2023-01-01. Posiciones en EPSG:32612.
- Un sondeo de vocabulario (una celda, solo para conocer los nombres de clase; sin tasas) mostró que las señales de tránsito son
  `object--traffic-sign--front|back` y que `object--sign--advertisement|store` son anuncios/rótulos de lote.

## Criterio (fijo)
- Unidad: tramo de 50 m × lado de la vía (perfil normal al eje OSM en el centro del tramo), igual que el MDS.
- Objeto vertical de borde (primario): `object--support--utility-pole`, `object--support--pole`, `object--street-light`,
  `object--fire-hydrant`, `object--traffic-sign--*`, `object--support--traffic-sign-frame`. No cuentan: anuncios y rótulos
  (`object--sign--*`), semáforos (cuelgan sobre el carril; solo en sensibilidad), marcas, banners.
- Asignación: objeto a un tramo-lado si su coordenada a lo largo del eje cae en el tramo (±25 m del centro) y su distancia lateral
  al eje es ≥ 3 m (los más cercanos al eje son camellón/eje/pórticos) y ≤ 30 m, del lado correspondiente. Distancia del objeto
  = distancia lateral al eje. **Tope del tramo-lado = la menor distancia lateral** de esos objetos. Sin objeto: sin tope (censurado,
  nunca viola).
- Semiancho del motor = extensión lateral del polígono medido+inferido+estimado (sin incierto) que contiene el eje (≤ 3 m);
  misma función que el MDS. Motores: v8 (`data/resultados/v8`) y v5 (`v5`), pareados (ambos con polígono).
- **Violación** = semiancho del motor > distancia al objeto más cercano − 0.5 m.
- Clases de ancho: <12, 12–15, ≥15 m (ancho total del motor v8 en el tramo).
- IC 95 % bootstrap percentil por vía (2000 remuestras de vías con reemplazo) de la tasa por motor y clase y de la diferencia v5−v8.
- Sensibilidad (no cambian el criterio primario): margen 0 m y 1.5 m; incluir semáforos; distancia mínima de objeto 5 m.
- Lectura: solo refuta sobrestimación. Un poste puede estar retranqueado tras banqueta, así que «no viola» no prueba asfalto, y
  el error de geolocalización de Mapillary (varios metros) suaviza el criterio. No se ajusta ningún umbral del motor. No se afirma < 5 %.
- Opcional (cruces): las líneas de alto/cruce peatonal son puntos en la API (sin extensión), por lo que no dan el ancho total del
  cruce; se documenta como no factible con esta fuente salvo que el resultado indique lo contrario.

## Resultados (corrida única, criterio sin cambios; 2026-12-03)
Script `scripts/mapillary_features.py` (551 consultas HTTP, 0 celdas saturadas); tramos en `docs/evaluacion/mapillary_features.csv`,
tasas en `mapillary_features_tasas.csv`. Motores v5 y v8 (`data/resultados`). Muestra: 12 426 tramos-lado con polígono en ambos;
**3 611 (29 %) con objeto de borde** (tope), 42 de 51 vías. Los demás quedan censurados (no violan, no cuentan en la tasa).

Tasa de violación (%) por clase de ancho (ancho de v8), IC 95 % bootstrap por vía:

| clase | n tramo-lado | vías | v5 | v8 | v5 − v8 (pp) |
|---|---|---|---|---|---|
| <12 m | 1279 | 38 | 51.1 [46.1; 55.3] | 34.1 [27.9; 40.0] | 17.0 [12.7; 20.9] |
| 12–15 m | 905 | 35 | 63.9 [56.8; 70.6] | 56.1 [48.4; 63.1] | 7.7 [5.0; 11.5] |
| ≥15 m | 1427 | 37 | 78.2 [72.0; 83.0] | 67.9 [62.1; 74.0] | 10.3 [6.7; 13.8] |
| todas | 3611 | 42 | 65.0 [58.7; 69.8] | 53.0 [46.8; 58.5] | 12.0 [9.2; 14.8] |

Sensibilidad «todas» v5/v8: margen 0 m 62.1/49.2; margen 1.5 m 70.8/59.0; con semáforos 66.1/54.0; objetos ≥ 5 m del eje 54.5/40.7.
La diferencia v5 − v8 queda entre 11.7 y 13.8 pp y su IC no incluye 0 en ninguna variante (ver CSV).

## Lectura
- Según la regla fijada: v5 viola más que v8 en las tres clases (IC de la diferencia sin 0): v8 sobrestima menos. Coincide con el MDS
  (v5 > v6), con otra fuente independiente y otra geometría de tope.
- **v8 viola en 53 % de los tramos-lado con objeto**, mucho más que con el MDS (6 %). No se afirma que sea error del motor: el criterio
  es muy ruidoso. Diagnóstico posterior a la corrida (no cambia el criterio): mediana de (semiancho v8 − distancia al objeto) = −0.1 m
  (percentiles 10/90: −10.1 / +6.4 m), es decir, postes y semiancho coinciden en mediana: los postes están al borde de la calzada y la
  geolocalización de Mapillary (varios metros) más el uso del mínimo entre varios objetos sesgan el tope hacia abajo, de modo que
  ~50 % es lo esperado aun con motor exacto. El exceso > 3 m (fuera de ese ruido plausible) es 24.5 % de los tramos-lado con objeto y
  > 5 m es 14.1 %; ese subconjunto es el que merece revisión (vías con más violaciones: Colosio 244/531, Reforma 176/258,
  General Reyes 175/257, Camino del Seri 167/301, General Piña 164/214, Monteverde 146/222).
- Tope débil y parcial: solo 29 % de los tramos-lado tiene objeto; poste retranqueado tras banqueta no refuta nada; no es medición de
  asfalto, no promueve nada a «medido» y no se afirma < 5 %. Sin ajuste de umbrales del motor.
- Utilidad real: **comparación relativa v5 vs v8** (robusta al ruido, mismo tope), no la tasa absoluta.

## Cruces (opcional)
No factible: `marking--discrete--stop-line` y crosswalk son puntos sin extensión en `map_features`, por lo que no dan el ancho total del
cruce; no se comparó con v8. Quedaría como trabajo con las imágenes (segmentación), fuera de esta tarea.
