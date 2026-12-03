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

## Resultados
(pendiente de corrida única)
