# Diagnóstico: por qué las fotos Mapillary 2015 no dan ancho (2026-12-04)
Script: `scripts/diagnostico_mapillary.py` (offline: meta_todos.json + detecciones en caché + miniaturas; sin token, sin API).
Limitación: `computed_rotation` no está guardada en meta_todos.json (se supuso cabeceo 0); no se pudo re-correr contra la API (sin MLY).

## Causa raíz (medida)
**Las fotos anteriores a ~2019 no tienen segmentación semántica en la API de detecciones de Mapillary**: solo objetos (postes, señales,
anuncios). Cero polígonos `construction--flat--road` ni `nature--sky` en todas las fotos antiguas con detecciones en caché:

| Vía (año de foto) | fotos con det. en caché | con `flat--road` | det. vacías |
|---|---|---|---|
| Kino 2015 | 170 | 0 | 126 |
| García Morales 2015 | 959 | 0 | 226 |
| Salazar 2015 | 157 | 0 | 62 |
| 14 de Abril 2015 | 11 | 0 | 3 |
| Paliza 2015/2017/2018 | 72 | 0 | 1 |
| 14 de Abril 2023 / 2025 (control) | 17 / 8 | 17 / 8 | 0 |

Etapa donde se pierde: **segmentación** (máscara de calzada vacía -> 0 puntos de suelo -> `ancho_union` None en las 72/240/86 estaciones).
No es la altura de cámara ni la geometría ni los filtros de completitud: nunca se llega a ellas. Con cabeceo 0 supuesto no hay un solo
auto detectado en fotos antiguas (`autos_validos` = 0), así que tampoco hay altura calibrable por autos.
Miniatura de Kino 2015 vista (400 px): foto legible (celular en tablero, calzada visible, mala exposición); falla la API, no la imagen.

## Corregido en `scripts/calle_lote.py` (sin tocar el método ni umbrales de validación)
1. Foto sin segmentación semántica -> **rechazada explícitamente** (`RECHAZOS['sin_segmentacion_<año>']`, impreso por vía) en vez de entrar vacía.
2. Altura global de cámara fuera de 1.2–3.5 m (caso 8.68 m en 14 de Abril: mediana absurda sin tope; la mediana por secuencia ya se acotaba a 1.0–2.2)
   -> `h_global_implausible`; las secuencias sin h propia se **rechazan** (`foto_sin_altura`), no se mide con ese valor.
   El valor por defecto 1.5 m (<10 autos) se conserva como antes (no altera resultados 2023+).
Emulación offline del pipeline real (`medir_estaciones` con detecciones en caché):

| Vía | fotos rechazadas por falta de segmentación | tramos |
|---|---|---|
| Kino | 166 (2015) | 0 |
| García Morales | 945 (2015) | 0 |
| Salazar | 151 (2015) | 0 |
| Paliza | 70 (2018) | 0 |
| 14 de Abril | 9 (2015) | 1 (foto 2023/25, cabeceo supuesto: no usar como medición) |

Comparación con anchos 2023+: **no hay traslape utilizable**; estas 5 vías no tenían ningún tramo medido con 2015 (0 completos) y las
pocas fotos 2023+ no alcanzan para comparar. Los 3 tramos de Mendoza con `anio_foto_mas_antigua`=2015 también mezclan fotos 2023+; el filtro solo quita
la parte 2015 (que no aportaba máscara).

## Negativos
- No se puede "acotar altura" ni "filtrar cámara no calibrada" para rescatar 2015: sin máscara de calzada no hay nada que escalar.
- Reintentar con otro año (2016-2022): 2018 (Paliza, 70 fotos) tampoco trae segmentación; el corte parece ~2019.
- Fotos 2015: no hay autos detectados -> sin autocalibración de altura aunque hubiera máscara.

## Siguiente paso (no hecho)
Segmentar localmente las miniaturas 2015 (ya descargadas, 13,156 archivos) con un modelo abierto gratuito de escenas urbanas
(p. ej. SegFormer/Mapillary Vistas o Cityscapes; revisar licencia NC/educativa) y calibrar altura con la cámara (celular en tablero ~1.2–1.5 m, sin validar)
o con anchos de carril/marcas; validar contra la ortofoto 2010 antes de usar. Sin eso, 2015 solo sirve para cobertura, no para ancho.
