# Referencias federales con coordenadas (pavimentación Hermosillo) — 2026-12-04
Resultado: **negativo, 0 filas añadidas** a `docs/evaluacion/referencias_m2.csv` (el archivo ni siquiera existe aún).
| Fuente | Resultado |
|---|---|
| transparenciapresupuestaria.gob.mx (SRFT/cartera, lat/lon + meta m²) | TLS incompleto (hoja YR2); WebFetch 503. No se desactiva verificación |
| repodatos.atdt.gob.mx | 403 Akamai; con User-Agent de navegador, datos.gob.mx (CKAN) sí responde |
| datos.gob.mx, 6 búsquedas (obra georreferenciada, cartera, recursos transferidos, pavimentación, kml, Sonora) | 0 conjuntos de obras con coordenadas/m². No existe el SRFT ni la cartera de inversión en el catálogo |
| Datastore bitácora electrónica / estado contractual obras / 3x1 (Hermosillo) | agregados por dependencia o localidad, sin lat/lon ni m² (3x1: 3 filas, solo montos) |
| SICT conservación de carreteras | red carretera federal, no calles urbanas |
| historico-compranet.buengobierno.gob.mx | TLS no verificable (raíz ISRG Root YR), ya documentado en referencia-licitaciones.md |
Crudos: `data/licitaciones/federal/` (ds_*.json = búsquedas CKAN; raw_*.json = filas Hermosillo).
Siguiente: si el almacén TLS incorpora ISRG Root YR / intermedio, bajar CSV SRFT (campos latitud, longitud, meta, unidad) y filtrar Sonora/Hermosillo; alternativa `agente:claude-local` (descarga desde la PC del usuario).
