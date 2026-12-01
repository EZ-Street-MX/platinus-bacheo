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

## Hallazgo más importante (siguiente paso)
**Ortofotos INEGI 1:10 000, 1 m, color, vuelo ≈2010**, gratuitas y descargables sin cuenta (términos INEGI con atribución).
Método completo: `docs/research/inegi-ortofotos.md` (API de catálogo por punto, patrón `.../geografia/ortofoto_1_10/<UPC>_b.zip`,
lectura del `.bil` y georreferencia), scripts en `scripts/poc/inegi/`. Hojas en color de Hermosillo: H12D41 d2, d3, d4, e1, e3, a4, b3
(faltan revisar c, f, d1, e2, e4, H12D31, H12D42).
Prueba Periférico Sur (zona común): INEGI 1 m **13,278 m²** vs OAM 6.5 cm **12,954 m²** → **+2.5 %**, IoU 0.74, desfase ≈2 m.
Consistencia entre imágenes (n=1 tramo, 10 años de diferencia), **no** exactitud de campo.
**Pendiente inmediato:** `platinus/fuente_inegi.py` (catálogo → descarga → BIL→GeoTIFF → registro), integrarlo al vigía y a
`unificada` (prioridad: menor GSD, luego más reciente; advertir imagen > 5 años) y medir Solidaridad completo. Agente detenido sin código.

## Resultados reales actuales
| Vialidad | Medido | Estimado (intervalo) | Incierto | Cobertura imagen |
|---|---|---|---|---|
| Periférico Sur (OAM) | 13,369 + 9 inferido | 13,849 | 1,295 | 37 % |
| Bulevar Solidaridad | 0 | 501,062 (436,409–994,171) | 16,210 | 0 % |
El estimado por carriles OSM salió −49.6 % vs imagen en el único tramo con verdad; usar solo como estimado.

## Descartado con prueba (no repetir; detalle en `docs/research/`)
Huellas de edificios Overture, Sentinel-2 (desmezcla y superresolución: MAE ≈6 m), INEGI WMS (6–7 m/px; GeoEye/WorldView
solo contornos), Satellogic EarthView (sin cobertura), Overture anchos (43/58,988), SAR Umbra/Capella (0 escenas),
trazas GPS OSM (densidad), KartaView (0 fotos), Esri/Google (términos prohíben extracción), Planet NICFI/NASA/ESA (requisitos).
Video y captura manual: excluidos por el usuario.

## Bloqueos
- Sin referencia independiente (campo o trazado humano) no se puede afirmar error < 5 %.
- Hugging Face Space: cupo CPU gratuito agotado; la app corre local con Docker.
- Codex sin issues activos (#91–#93 `en-pausa`). ChatGPT/Claude local: #12, #64, #81, #95, #112, #114 abiertos.

## Siguiente IA debe
1. Implementar `fuente_inegi.py` + integración (arriba) y medir Solidaridad y Periférico Sur con INEGI.
2. Comparar INEGI vs OAM en más tramos si aparecen; recalibrar intervalo del estimado (`unificada.calibrar_estimado`).
3. Revisar la mesa #112 y responder críticas; mantener `TASKS.md`.
