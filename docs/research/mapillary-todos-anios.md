# Mapillary 2011+ en las 51 vías prioritarias (2026-12-04)
Datos: `docs/evaluacion/mapillary_cobertura_todos_anios.csv` (estaciones cada 50 m, foto a <= 25 m del eje). Scripts: `scripts/cobertura_todos_anios.py`, `scripts/calle_lote.py --todos`.
- Cobertura media por vía: **34.8 % (2023+) -> 49.4 % (2011+)**. Vías < 10 %: 21 -> 10; < 20 %: 25 -> 17; >= 50 %: 18 -> 26.
- Fotos <= 25 m del eje: 2011-2015 12,708 (18 vías >= 20 % solo con ellas); 2016-2019 1,617; 2020-2022 538; 2023+ 38,077. Lo antiguo es casi todo 2015 (un solo barrido por vía).
- Pasan de < 50 % a >= 20 %: 16 vías (ej. Quiroga 4.2 -> 42.4, García Morales 0.7 -> 98.1, Kino 0 -> 98.7, Paliza 7.3 -> 53.7, Salazar 1.1 -> 65.6).
- Miniaturas 2048 px de fotos < 2023 (<= 1 cada 10 m por secuencia y sentido): 13,156 archivos, 3.2 GB en `data/mapillary/<slug>/thumbs_todos/`.
- Método v2 (sin cambios) en esas 16 vías -> `data/resultados/mapillary_todos/` (cada tramo con `anios_fotos`, `anio_foto_mas_antigua`, `fecha_mas_reciente`).
  **Resultado: la cobertura de fotos NO se convierte en ancho.** Solo 87 tramos completos en total (Mendoza 54, Luis Orci 10, Gastón Madrid 7, Garmendia 7; resto 0-3).
  García Morales, Kino, Paliza, Salazar, 14 de Abril: 0 tramos pese a 54-99 % de cobertura; Quiroga 15 tramos, 0 completos.
- Causa probable (no verificada): las fotos de 2015 pasan `elegir` (tienen `computed_rotation`) pero fallan en la segmentación/horizonte/altura de cámara
  (h de cámara forzada a 1.5 m en varias vías, 8.68 m en 14 de Abril = valor absurdo); o solo una calzada con fotos. Falta inspeccionar miniaturas, no se hizo.
- KartaView (`api.kartaview.org/1.0/list/nearby-photos`, radio 20 km en 3 puntos y bbox de Hermosillo): 0 fotos en total, sin filtro de fecha (el mismo endpoint sí devuelve fotos en Nueva York). Panoramax (api.panoramax.xyz, panoramax.openstreetmap.fr, panoramax.ign.fr; bbox Hermosillo, con y sin filtro 2011-2022): 0. No hay nada antiguo.
- Siguiente paso sugerido: diagnosticar por qué falla `calle_medir` con fotos de 2015 (p. ej. Boulevard Kino) antes de ampliar; los anchos 2015 no sustituyen la ortofoto 2010 sin esa validación.
- Licencia: Mapillary CC BY-SA 4.0 (atribuir a Mapillary y contribuyentes).
