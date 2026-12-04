# HANDOFF — estado para la siguiente sesión
**Fecha:** 2026-12-01 · **Base:** `main` · Reglas: `AGENTS.md` · Pendientes: `TASKS.md` · Decisiones: `docs/DECISIONS.md`

## Qué hace PLATINUS hoy
- `python -m platinus.unificada "<bulevar>"` / `GET|POST /api/medir_auto` / `GET /api/medir_auto/{nombre}.kmz`:
  identifica la vía (índice OSM local), mide por IA donde hay ortofoto registrada y estima el resto con intervalo
  empírico; categorías **medido / inferido / estimado / incierto** sin doble conteo; KMZ por categorías (visor Google Earth).
- Motor de imagen v5.1 (`platinus/contexto.py`, `calzada.py`, `medicion.py`): bordes por ancho robusto medido en imagen,
  inferencia bajo sombras/vehículos/follaje solo con evidencia bilateral de la misma calzada, corte por topología, multitemporal.
- Vigía de imágenes abiertas (`platinus/vigia_imagenes.py` + Action semanal `vigia-imagenes.yml`): OAM, Maxar, Satellogic.
- También: catálogo ciudad (5,216 vías), lotes, proyectos/historial, presupuesto, Excel/CSV/GeoJSON/KML/PDF, Docker, CI+e2e.
- Ejecutar: `pip install -e ".[dev]"`; índice `python -m scripts.build_index --pbf data/sonora.osm.pbf`
  (extracto en download.openstreetmap.fr; **reconstruir tras cambios en `names.py`**); `uvicorn platinus.api:app`.

## INEGI 1 m implementado (2026-12-01)
`platinus/fuente_inegi.py`: catálogo por rejilla (41 hojas color 1 m, vuelo 2010, cubren toda la ciudad; caché
`data/inegi_catalogo.json`) → ZIP → BIL→GeoTIFF → registro. `unificada` descarga sola las hojas faltantes (`AUTO_INEGI`,
apagado en CI) y une hojas contiguas como mosaico VRT (`_campanas`). CLI: `python -m platinus.fuente_inegi "<vía>"`.
Segmentación corregida (DECISIONS #25): sin 2 grupos, asfalto = cercano a la referencia del eje en V y r−b.
Cota saturada (asfalto sigue más allá de la cota OSM, fuera de otra calzada y de nodos de cruce) → `incierto`.

## Resultados reales actuales (INEGI 2010, sin validación de campo)
| Vialidad | Medido | Incierto | Estimado | Cobertura | Corredor |
|---|---|---|---|---|---|
| Periférico Sur | 48,660 | 2,883 | 0 | 100 % | 1.5 km |
| Bulevar Solidaridad | 723,839 | 87,234 | 5,484 | 98.9 % | 20.1 km |
INEGI vs OAM zona común: +2.5 % (n=1). Estimado OSM subestima ×2.8 (calibración n=1). Imagen de 2010: obras posteriores no aparecen.

## Descartado con prueba (no repetir; detalle en `docs/research/`)
Huellas de edificios Overture, Sentinel-2 (desmezcla y superresolución: MAE ≈6 m), INEGI WMS/SIIV/post-2010 (6–10 m/px; GeoEye/WorldView
solo contornos), Satellogic EarthView (sin cobertura), Overture anchos (43/58,988), SAR Umbra/Capella (0 escenas),
trazas GPS OSM (densidad), KartaView (0 fotos), Esri/Google (términos prohíben extracción), Planet NICFI/NASA/ESA (requisitos).

## Motor actual v8 (2026-12-03) — cadena v3→v8 con evidencia en docs/research/; decisión: panel-decision.md
v3 Otsu (FP huellas 24.9→4.6 %), v4 oclusión, v5 terreno→rechazado, v6 borde por escalón (Mapillary eval: sesgo +5.9→+0.9 m,
MAE 8.1→4.6 m; por clase: auditoria-panel.md), v7 límite físico MDS INEGI 1.5 m (mds-limite-fisico.md; MDS refutó v5 en todas
las clases: mds-refutacion.md), v8 asfalto saturado de vías OSM vecinas → excluido (incierto-51-causa1.md; medido igual).
Oficial = RANGO v8–v5 SIN doble conteo (unión, scripts/total_union_51.py): 4.22–5.39 M m² + 1.08 M incierto
(suma por vía 4.31–5.50 + 1.09; rango_m2_v8.csv). Auditoría 51: auditoria-51.md (Río Sonora N/S comparten 29 k m²).
Ciudad (en pausa, foco 51 por el usuario): poblar_ciudad.py / poblar_sin_nombre.py reanudables (ciudad-completa.md);
expansión 2010→2017 Landsat 108 km, 2017→2025 23 km (expansion-ciudad.md); vista Ciudad + teselas (capa_ciudad.py).
Mapa de imágenes (toda la ciudad): INEGI 2010 1 m, S2 2025 10 m, OAM 2020 (parcial), Mapillary (env MLY) — imagenes.py, mapillary.js.
Ref. real única: licitación Colosio 2018 (+29 % v7; desglose colosio-licitacion.md: 9.2 % del asfalto está en bocacalles).
Apagados con evidencia negativa: sombra-bordillo (v8s), techos, concreto 1 m, Codex #140. Codex integrados #142,#148–151,#155–157.
2026-12-04 experimentales (no oficiales): v10x4 continuidad de franjas (+68 k m², continuidad-franjas.md); v11x borde por banda
axial (−5 % vs v10x4, mejora no significativa; medido-frontales.md: a 1 m/px tierra≈asfalto, siguiente = límite de lote geométrico).
Validación licitaciones 9/11 (PRUEBA n=4, sesgo +24 %). Negativos: GEE/Colab sin VHR (gee-colab.md), AlphaEarth, Mapillary <2019.
Calibración pendiente del usuario: 30 puntos regla Google Earth Pro (docs/evaluacion/ge_*.csv/kml, partición congelada).

## Bloqueos
- Sin referencia independiente no se puede afirmar error < 5 % → #117 (ChatGPT: m² en licitaciones públicas).
- Hugging Face Space sin cupo; la app corre local con Docker.

## Siguiente IA debe
1. PRIORIDAD: imagen/medición reciente (2023+). Buscado y sin fuente libre VHR (docs/research/recientes-*.md, alt-*.md):
   OAM solo 0.3 km² (2020); Maxar Open/Umbra/Capella/PC/Copernicus 0; gobierno MX no publica (Catastro tiene vuelo interno).
   CSDA WV3 (62 escenas 0.31 m): EULA solo investigadores con fondos NASA → NO usar (rehusado; recientes-catalogos.md).
   Pendiente: token Mapillary nuevo para ~10 vías con 20–47 % cobertura (scripts/calle_lote.py --min-pct 20).
   Mapillary (token del usuario, solo env MLY): 51 vías ≥80 % cobertura en 10; ancho 2D por calzada ≈ +21 % vs 2010 (n=12),
   3D sfm_cluster negativo (suelo sin puntos). Mapa: capa «Ancho actual (fotos 2023+)» en /mapa.html.
   Derecho de vía MGN 2020 (manzanas) = tope superior (scripts/poc/ddv_manzanas.py). Sentinel-2 2017→2025: corredores sin cambio grueso.
2. Motor (suspendido por el usuario hasta tener imagen reciente): ramas claude/incertidumbre (WIP) y frentes #132–#137.

