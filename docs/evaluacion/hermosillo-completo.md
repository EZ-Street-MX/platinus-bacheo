# Corrida de Hermosillo completo

Corrida local de 86,6 s con 105 bloques, índice Sonora OSM de 2026-11-19 01:17:55 UTC (ODbL),
y ortofoto OpenAerialMap / Open Imagery Network de tirogue, Periférico Sur, 2020-01-17 (CC BY 4.0).
Catálogo de vialidades nombradas con clases vehiculares especificadas dentro de `config.BBOX_CIUDAD`.
Los tramos con suelo etiquetado como no pavimentado quedan fuera de la superficie modelada.
El análisis por imagen remuestreó a 0,30 m para acotar memoria y usó el motor clásico contextual.
Las cifras separan cobertura de imagen y anchos OSM o supuestos; las áreas no se suman entre métodos.

| Clase | Vialidades | Rodamiento modelado (m²) | Asfalto + concreto etiquetados en OSM (m²) | Asfalto medido en imagen (m²) |
|---|---:|---:|---:|---:|
| Troncal | 18 | 1 179 566,57 | 906 391,93 | — |
| Primaria | 23 | 2 338 241,00 | 1 265 836,90 | 14 532,84 |
| Secundaria | 32 | 1 524 018,09 | 443 437,81 | — |
| Terciaria | 110 | 2 262 957,76 | 470 378,19 | — |
| Residencial | 5 033 | 12 581 419,00 | 921 473,98 | 4 575,74 |
| Total | 5 216 | 19 886 202,43 | 4 007 518,81 | 19 108,58 |

El modelo sitúa 29 944,19 m² de rodamiento dentro de la huella envolvente de la ortofoto (0,151 %).
Hubo algún resultado de imagen en 17 vialidades. La huella puede contener nodata, y el área medida por imagen
no incluye materiales que el motor clasificó como excluidos o inciertos. Los 15 878 683,62 m² restantes
del rodamiento modelado sin etiqueta de asfalto o concreto no se pueden contabilizar como pavimento confirmado.

Para repetir, prepara el índice y coloca el GeoTIFF con sus metadatos en el directorio de ortofotos.
Ejecuta `python -m platinus.ciudad --salida data/hermosillo-resultados.json` para generar JSON y Excel.
Los bloques se guardan en caché y se reutilizan al repetir la misma consulta.

Fuentes: [extracto Sonora OSM](https://download.openstreetmap.fr/extracts/north-america/mexico/sonora-latest.osm.pbf)
y [ortofoto OpenAerialMap](https://oin-hotosm-prod.s3.amazonaws.com/5e223b0250259f000541fc3a/0/5e223b0250259f000541fc3b.tif).
