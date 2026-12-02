# Cobertura de imágenes recientes por vía y calzada (2026-12-02, Claude)

Medida: % de estaciones cada 50 m (por calzada OSM A→B / B→A / ambos) con ≥1 foto a ≤25 m. Datos: `docs/evaluacion/cobertura_imagenes.csv`
(51 vías × fuente × calzada: 2023+, 2020+, 2020+ a ≤10 m, panorámica, cualquier época, fecha más reciente, nº secuencias/usuarios) y
`docs/evaluacion/cobertura_brechas.csv` (tramos sin foto 2020+, con razón y coordenada). Código: `platinus/fuente_fotos.py`,
`scripts/cobertura_imagenes.py`, `tests/test_fuente_fotos.py` (sin red). Caché `data/fotos/`.

## Resultado: NO se alcanza 100 %; el techo es Mapillary
| Métrica (51 vías, estaciones agrupadas) | ≥80 % | 50–80 % | <50 % | <10 % |
|---|---|---|---|---|
| Foto 2023+ ≤25 m | 10 | 7 | 34 | 19 |
| Foto 2020+ ≤25 m | 10 | 7 | 34 | 18 |
| Cualquier época (2015+) | 15 | 11 | 25 | 10 |
Global: 41.9 % de estaciones con foto 2023+ (42.2 % con 2020+, 59.0 % con cualquier año). Ampliar a 2020–2022 casi no aporta (+0.3 pp).
Fotos Mapillary en las 83 teselas z14 de las vías: 2015: 19.6k, 2017-18: 2.7k, 2021: 0.6k, 2022: 1.0k, 2023: 35.2k, 2025: 6.0k; 2024: 0; 2019 y 2026: 0.
Por calzada es peor: solo 8 vías tienen ≥80 % en su peor calzada (≥20 estaciones); 37 con <50 %.

## Mapillary a fondo (hecho)
- Teselas vectoriales `tiles.mapillary.com/maps/vtp/mly1_public/2/14/x/y` (capa `image`: fecha, rumbo, `is_pano`, `creator_id`, secuencia),
  todos los años, sin límite de 2000/celda. Contraste con la API en Navarrete: las 2980 fotos 2023+ de la API están todas en las teselas
  (superconjunto). Posición de teselas = GPS bruto (mediana 7.8 m, P90 27 m vs `computed_geometry`): umbral 25 m algo laxo/ruidoso.
- **`is_pano` = 0 en las 83 teselas y en la API (Kino, Gaxiola, Quijada, B. Juárez)**: no hay panorámicas 360°; no sirven para ver ambas calzadas.
- Usuarios distintos: se cuentan (`n_usuarios_2020`); no hay cobertura extra por usuario, todo está ya en las teselas.
- Brechas: 462 tramos (≈221 km·calzada): sin foto a <50 m 91.7 km; solo fotos ≤2019 (casi todo 2015) 102.6 km; foto 2020+ a 25–50 m 26.3 km.

## Vías sin imagen reciente útil (% 2020+ / % cualquier época)
<10 % reciente: B. Juárez 0/6, Quijada 0/8, Gaxiola 0/0, Américas 0/2, Vado del Río 0/0, García Morales 0/100 (solo 2015),
I. Salazar 1/66, Kino 3/100 (solo 2015, 5 fotos 2021), Paliza 3/51, Las Torres 3/6, L. Cárdenas 4/4, F. Serna 4/16, López del Castillo 4/6,
Quiroga 5/42, Á. García Aburto 5/7, López Portillo 9/9, G. Muñoz 10/15, Arreola 10/12.
10–50 %: Gándara, Mazatán, Real del Arco, Garmendia, 14 de Abril, Quintana Roo, Obregón, Rodríguez, Pino Suárez, Gastón Madrid, Nayarit,
Solidaridad (26), Orci, Progreso (42), Mendoza (47), Yáñez (50). Razón dominante: Mapillary no tiene secuencias recientes en esas calles
(calles interiores) o solo una calzada recorrida. Los tramos «ambos» (vías bidireccionales de OSM) suelen dar 0 %.

## Otras fuentes (consultas reales 2026-12-02)
| Fuente | Resultado |
|---|---|
| Panoramax (`api.panoramax.xyz`, `panoramax.openstreetmap.fr`) | 0 fotos: search vacío, teselas `/api/map` 204 en Hermosillo/Sonora. Integrado en `fuente_fotos.fotos_panoramax` (repetir cuando cambie) |
| KartaView (`api.openstreetcam.org`) | Conecta el proxy pero el TLS no responde (origen caído); `kartaview.org/1.0/list/nearby-photos` = 404. Sin datos |
| OAM | 1 escena (2020-01-17, 7.5 cm, ≈0.3 km², colonia); sin nuevas |
| Maxar Open Data | 55 eventos; ninguno en México |
| Panorámicas / Hivemapper / Flickr / Commons / Wikiloc / Mapilio | Bloqueados por el proxy (ver abajo); no probados |

## Hosts a permitir (exactos)
`commons.wikimedia.org`, `api.flickr.com`, `www.flickr.com`, `live.staticflickr.com`, `upload.wikimedia.org`, `panoramax.ign.fr`,
`api.mapilio.com`, `api.beesmaps.com` / `hivemapper.com`, `wikiloc.com`. Expectativa baja: fotos sueltas (Commons/Flickr) no cubren calles
50 m a 50 m; Bee Maps/Hivemapper requiere clave (probable tier de pago o solicitud). Prohibidos: Google/Bing/Apple/Yandex.

## Conclusión
Con fuentes abiertas accesibles, la cobertura reciente de las 51 vías es ~42 % de estaciones; ~16 vías <10 %. Cerrar brechas exige captura nueva
(fuera de las reglas: sin campo/videos) o ampliar umbral con imágenes 2015 (Mapillary, 59 %) como evidencia de baja vigencia explícita.
