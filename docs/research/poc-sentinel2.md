# PoC alternativa 5: desmezcla espectral Sentinel-2 para ancho de calzada

Fecha: 2026-12-01. Investigación, no producción. Scripts en `scripts/poc_sentinel2/` (datos descargados fuera de git).

## Método
- Escenas: Sentinel-2 L2A, tile 12RVT (Element84 STAC / sentinel-cogs), 9 fechas 2020-05-04 a 2020-07-03 (nubes <1 %), ventana ~6.8x17 km descargada vía /vsicurl/. Bandas B02,B03,B04,B08,B11,B12 (B11/B12 remuestreadas bilineal de 20 a 10 m) y SCL (se enmascara todo salvo clases 4-7). Mediana temporal por píxel. Reflectancia = DN/10000.
- Endmembers: asfalto, vegetación (mediana de NDVI>0.35 de la escena), suelo y concreto/techos (k-means k=7 sobre píxeles NDVI<0.15; suelo = cluster mayor, concreto = cluster más brillante con >300 px). Dos variantes de asfalto:
  - A: 53 píxeles >=95 % dentro de la máscara OAM (fuga parcial de verdad de terreno, solo en el endmember).
  - B: independiente: 30 % más oscuro de píxeles sobre ejes OSM de Blvd. Solidaridad (5 carriles), NDVI<0.12.
- Desmezcla: NNLS con suma-a-1 por fila aumentada (peso 10), por píxel.
- Ancho equivalente = Σ fracción_asfalto × 1 m en transecto perpendicular ±40 m cada 20 m sobre el eje OSM (interpolación bilineal).
- Verdad de terreno: `oam_periferico_v51.json` (`geometria_asfalto`, OAM 2020-01-17, 6.5 cm) intersecada con el mismo transecto (ancho total de ambos sentidos). 20 estaciones con transecto dentro de la imagen (~400 m del Periférico Sur, eje este 322142221+322142225). Verdad: media 29.5 m, rango 20-46, desv. 5.7 m.

## Resultados Periférico Sur (n=20 estaciones, ancho total ambos sentidos)
| Estimador | Endm. | media (m) | sesgo (m) | MAE (m) | RMSE (m) | r |
|---|---|---|---|---|---|---|
| Integral cruda (especificada) | A | 47.1 | +17.6 | 19.0 | 22.0 | -0.18 |
| Integral cruda | B | 42.8 | +13.3 | 15.2 | 18.2 | -0.15 |
| Integral menos fondo (media de extremos ±32-40 m) | A | 27.1 | -2.4 | 5.0 | 6.8 | 0.28 |
| Integral menos fondo | B | 24.6 | -4.9 | 6.1 | 7.5 | 0.34 |
Variantes por ventana de 150 m (3 ventanas): cruda A +8, +29, +16 m; menos fondo A -1.7, -5.0, +0.2 m; B -4.9, -6.2, -2.9 m. Con ventanas de 100 m y 200 m (4 y 2 ventanas) la cruda da MAE 13-18 m. El "menos fondo" se eligió entre 4 variantes tras ver la verdad: el sesgo cercano a 0 es en parte post hoc; no es una precisión demostrada.

Perfil transversal medio (endm. A): la fracción de asfalto cae de 0.97 en el eje a ~0.5 en el borde real (±20-24 m) y NO llega a 0: 0.20-0.40 en el fondo (|off|>=28 m) porque suelo oscuro, sombras y techos oscuros se desmezclan parcialmente como asfalto (suelo y asfalto son espectralmente cercanos en el desierto urbano; concreto/techos entran con 0.3-0.4 de fracción). La función de dispersión de 10 m (la calzada ocupa ~3 píxeles) difumina ±10-15 m.

## Solidaridad: consistencia con carriles OSM
Ancho (integral menos fondo, endm. A) por vía OSM primary >300 m, mediana de estaciones: 5 carriles = 23.8 m (n=1008); 4 carriles = 30.0 m (n=527); 2 carriles = 28.8 m (n=40). No es monótono con el número de carriles (la vía 5 carriles tiene menos ancho que la de 4), por lo que la señal no es consistente con OSM. Causas probables: cada way es un solo sentido y el transecto de ±40 m captura el otro sentido solo cuando los cuerpos están cerca; la composición del entorno (lotes baldíos vs construido) cambia el fondo; el way 423981050 se sale de la ventana (2.3 m, descartar). Sin verdad de terreno en Solidaridad no se puede cuantificar error.

## Limitaciones
- Muestra pequeña: un solo tramo de ~400 m, 20 estaciones, 2-4 ventanas. Error de ventana no estadísticamente robusto.
- Fechas: OAM 2020-01-17 vs S2 mayo-jul 2020; obras o repavimentación entre fechas no verificadas.
- Aceras, camellones pavimentados y concreto: no separables a 10 m; el verdad OAM también excluye 8,029 m² de "pavimento contiguo".
- Autos: la mediana temporal reduce pero no elimina tráfico denso; el ancho carril-a-carril varía solo ±4 m dentro del tramo (menos que el error).
- Dependencia del fondo local (suelo/techos) y de la elección de endmembers (A vs B cambia ±2.5 m).

## Veredicto
Con 10 m, la integral de fracción de asfalto especificada NO sirve: sobreestima 13-18 m (45-60 %) por fondo espectralmente similar. Restando el fondo local se llega a MAE ~5-6 m (17-20 % del ancho de ~29 m), sesgo -2 a -5 m, pero con correlación casi nula (r 0.3) con la variación real de ancho entre estaciones y sin consistencia con carriles OSM en Solidaridad. El objetivo "±2-3 m" NO se cumple ni se acerca de forma demostrable. Posible uso: indicador grueso del orden de magnitud (± 6 m) o variable auxiliar para un modelo estadístico (alt. 7), no como medición base. No usar para m² de entrega.
