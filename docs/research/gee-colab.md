# Google Earth Engine + Colab como alternativa (2026-12-04)

Earth Engine (GEE, plataforma de análisis, uso no comercial/educativo gratuito con registro) ≠ Google Earth Pro (visor).

## Pruebas reales hechas desde la nube (sin cuenta GEE)
- Catálogo oficial completo vía STAC público (`earthengine-stac.storage.googleapis.com`): **1,199 colecciones**, 135 proveedores.
  Con resolución ≤5 m solo hay **45**; fuera de SkySat y NICFI, todas son nacionales de otros países (NAIP y NEON de EE. UU.; Países Bajos, España, Suiza, Finlandia, Estonia, Letonia, Eslovaquia, Brandeburgo, Inglaterra) o polares (ArcticDEM, REMA).
- Candidatas que podrían tocar Hermosillo:

| Colección | Resolución | Fechas | Licencia | Valor para PLATINUS |
|---|---|---|---|---|
| SKYSAT/GEN-A/PUBLIC/ORTHO/RGB y MULTISPECTRAL | 0.8–1 m | 2014-07 – 2016-12 | CC-BY-4.0 | Programa "Skybox for Good" y crisis; huellas no listadas sin cuenta → **pendiente prueba en notebook** (esperado 0) |
| Planet NICFI Americas | 4.77 m | 2015–2026 mensual | NC, fin forestal tropical, alta aparte | No submétrico; excluye zonas de bajo bosque; Planetary Computer devolvió 0 ítems incluso en Amazonía (colección vacía allí) |
| Open Buildings Temporal | 4 m efectivo | 2016–2023 | CC-BY-4.0 | Solo edificios (ya descartado: recientes-metodos.md) |
| Satellite Embedding V1 (AlphaEarth) | 10 m | 2017–2024 anual | CC-BY-4.0 | Cobertura global; 10 m no resuelve el borde. Posible apoyo de cambio, igual que S2 |
- Catálogo comunitario (`community_datasets.json`, 4,401 entradas): imágenes VHR solo de eventos Maxar/NOAA (fuera de México), Santa Rita (Arizona), Urban Sky (EE. UU.) y el subconjunto de OAM (ya usado: 0.3 km²). **Sin ortofotos de México.**
- `assets.planet.com` está bloqueado por la red de la sesión; no se pudo leer la lista de países NICFI.

## Prueba con cuenta (pendiente del usuario)
`notebooks/gee_hermosillo.ipynb` (Colab): consulta **solo metadatos** de las 45 colecciones ≤5 m, SkySat MS, Embedding, S2 (control) y OAM sobre el bbox de Hermosillo. Devuelve el número de imágenes, las fechas y m/px en `gee_hermosillo.csv`. No descarga imágenes.

## ¿Correr nuestro modelo en la nube sin tokens?
- **Colab (CPU gratis, ~12 GB RAM)**: sí puede correr `platinus.unificada` tal cual. El motor baja solo las hojas INEGI dentro de la sesión, sin descargas manuales y sin consumir tokens de Claude.
  Límites: sesiones de máx. ~12 h que se cortan por inactividad; el repo es privado y necesita un token de GitHub en los Secretos de Colab.
- **GEE server-side**: portar el motor (bordes, topología, shapely) a la API de GEE no es viable. Solo tendría sentido para S2/Landsat/Embedding (≥10 m), que ya procesamos localmente.

## Conclusión provisional
GEE no aporta imagen submétrica reciente de Hermosillo según su catálogo; la única submétrica pública (SkySat 2014–16) está por confirmar con el notebook. Su valor real es como **cómputo gratuito** (Colab) y como acceso a S2/Landsat/Embedding a escala ciudad.
