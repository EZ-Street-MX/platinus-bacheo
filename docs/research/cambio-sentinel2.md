# Indicio de cambio con Sentinel-2 (10 m) por tramo de 50 m

Fecha: 2026-12-02. `scripts/cambio_sentinel2.py`; salida `data/resultados/sentinel2/<slug>.geojson` (fuera de git) y `docs/evaluacion/cambio_sentinel2.csv`.
**Indicio heurístico de cambio, NO medición** de ancho ni de m² (10 m no mide ancho: `poc-sentinel2.md`).

## Método
- Escenas: Sentinel-2 L2A, Element84 earth-search (STAC) y COGs `sentinel-cogs` por `/vsicurl/` (ventana única ~19.7x22 km, mosaico de los tiles 12RVT y 12RWT), nubes <5 %, temporada seca mar-jun.
  Reflectancia = DN·scale+offset de los metadatos STAC (necesario en 2025: línea base >=04.00 trae offset -1000). Solo SCL 4-7. Mediana por píxel.
- "Antes": **2017-03-26 a 2017-06-29, 9 escenas** (no hay L2A con nubes <5 % en earth-search antes de 2017 en esta zona; el título "2016" no se cumple). "Ahora": **2025-03-04 a 2025-06-27, 34 escenas** (existe 2026, no usado para mantener 2025).
- Índices: brillo=(B02+B03+B04+B08)/4, NDVI, BSI. Dentro = píxeles (centro) en el asfalto 2010 del motor (medido+inferido, `platinus.mapa._asfalto_motor`) dentro de una ventana de ±30 m con extremos planos del tramo (eje por `corridor.identificar`, como `calle_lote.py`). Corona = franja 5-15 m fuera de ese asfalto (se omite 0-5 m: píxel mezclado).
- Delta = ahora-antes por tramo; z robusto = (delta - mediana de todos los tramos)/(1.4826·MAD) con los 8,3 mil tramos de las 51 vías (quita el desfase radiométrico entre fechas).
- Reglas (umbrales heurísticos, sin calibrar con verdad): obra_nueva = |z|>3 dentro y en corona; ampliacion = z_NDVI o z_BSI de corona < -2.5 y el brillo de la corona se acerca al del asfalto; repavimentacion = |z_brillo dentro|>3; sin_datos = <3 px válidos. Confianza solo "media"/"baja" (>=10 px y >=3 escenas); nunca "alta".

## Resultado (51 vías, 0 fallos, ~384 km de eje)
km: sin_cambio 332.4; posible_repavimentacion 9.6; posible_ampliacion 0.6; posible_obra_nueva 12.3; sin_datos 28.2. Tramos con confianza media: 4,460 de 8,0 mil. Vías con más % de tramos con posible cambio: Blvd. Francisco Serna 33 %, Camino del Seri 22 %, Carlos Quintero Arce 21 %.

## Limitaciones
- Sin verdad de terreno: no se sabe cuántas alertas son reales (precisión/recall desconocidos); z>3 con cola pesada genera falsas alarmas por sombras, vehículos, vegetación de temporada y diferencias de escena.
- Pocas escenas "antes" (9, dos tiles) y NDVI de la corona depende de la humedad de cada primavera.
- 10 m: la corona de 5-15 m son 1-2 píxeles; la ampliación de un carril (3.5 m) apenas se detecta (solo 12 tramos).
- Reglas elegidas a priori, sin ajuste; no usar para m² ni para decidir obras. Útil para priorizar revisión.
