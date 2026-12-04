# Referencias geoespaciales de calzada (Hermosillo) — resultado negativo (2026-12-04)
Objetivo: KML/KMZ/GeoJSON/SHP/DWG con polígonos de calzada, secciones o anchos de arroyo para comparar con v8.
Resultado: **no se encontró ningún archivo con coordenadas utilizable**; no se creó `comparar_ref_geo.py` ni CSV (no hay qué comparar).
- OSM `area:highway`/`width`: ya descartado (11 polígonos en la ciudad, 0 de calzada; ver alternativas-medicion.md). Overpass hoy:
  `ws_closed_mid_exchange`/406 desde el proxy; no se re-extrajo (resultado previo vigente).
- IMPLAN (implanhermosillo.gob.mx, 200 OK): sin enlaces a SHP/KML/GeoJSON; PMDUH solo PDF (`data/pmduh/`).
- datos.gob.mx: API CKAN responde 403 (Akamai) desde el entorno; no verificable.
- Zenodo (CC-BY-4.0): solo datasets de caminabilidad de Hermosillo (conteos peatonales, encuestas; ids 14291451, 23985191),
  sin geometría ni anchos de arroyo.
- GitHub (búsqueda "hermosillo vialidades"): 0 repositorios. repositorioinstitucional.uson.mx: inaccesible (curl 000).
- Auditorías viales de Movilidad y Transporte Sonora (PDF, movilidadytransporte.sonora.gob.mx): tramos puntuales
  (De la Plata, Colosio-Capri, Encinas-UNISON); anchos en texto/planos, sin coordenadas; no cubren las 51 vías.
- Tesis (UAQ sobre Hermosillo, UNAM): sin anchos medidos con cinta georreferenciados localizados.
Siguiente paso posible (issue `agente:chatgpt`): extraer secciones tipo de las auditorías viales y de la licitación
BID/NADBank "Proyectos ejecutivos para vialidades en Hermosillo" (nadb.org, PDF) como puntos de control manuales-offline (no automatizables), solo ~5 tramos.
