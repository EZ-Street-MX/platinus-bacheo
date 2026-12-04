# Referencias m² del Gobierno de Sonora (SIDUR/Boletín/ICRESON/Transparencia) — 2026-12-04
## Resultado: sin referencia primaria obtenida
| Host | Resultado (curl desde cloud, sin evadir) |
|---|---|
| sidur / boletinoficial / transparencia / www.sonora.gob.mx | 403 reto Cloudflare (también PDFs directos del Boletín hallados por búsqueda, p. ej. 2025/09/2025CCXVI19II.pdf) |
| icreson.gob.mx | 522 (origen caído) |
| oficialiamayor.sonora.gob.mx, proyectopuente, correorevista, lja.mx, micartadehoy | fuera de la lista de red permitida (ENOTFOUND) |
WebSearch (2 consultas) solo devolvió prensa; los buscadores indexan PDFs del Boletín pero no se pueden bajar. No se guardó ningún PDF en `data/licitaciones/`.
## Hallazgos (solo secundarios, vía snippets de búsqueda; añadidos a `docs/evaluacion/referencias_m2.csv`)
- Blvd. García Morales, Quiroga–aeropuerto, ~3 km x 10.5 m = 66,600 m² (SIDUR, 2022); conflicto de inversión 21 vs 42 M.
- Blvd. García Morales recarpeteo "6 mil metros" (2022): probablemente ml, tramo desconocido.
- Blvd. Quiroga extensión norte: 28,000 m² carpeta (SIDUR, ~2018), tramo parcial.
- Progreso y Escalante 2026 son municipales (Escalante 40,400 m² no está en las 51); sin m² de Progreso en lo visto.
Ninguna sirve como referencia independiente <5 % (n sin documento primario, tramos imprecisos).
## Siguiente
Permitir en la red: oficialiamayor.sonora.gob.mx, y los hosts de prensa citados; o issue `agente:claude-local` para bajar PDFs del Boletín (CCXV–CCXVI) desde el navegador del usuario.
