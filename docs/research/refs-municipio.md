# Referencias municipales de m² (catálogos de licitación, Hermosillo) — 2026-12-04

**Fuente nueva y útil**: portal de transparencia del Ayuntamiento, `www.hermosillo.gob.mx/portaltransparencia` (entidad 14, Dirección General de
Desarrollo de Infraestructura; POST `consulta.aspx` tipo=6, pIdentidad=14, pAnio=0..2026; 562 licitaciones 2015-2026, sin captcha). Cada licitación enlaza
`download.aspx` con convocatoria, contrato, fallo y un zip de Bases con el **catálogo de conceptos en .xls/.xlsx con cantidades en m²**
(los contratos/actas son escaneos sin m²; el m² está solo en el catálogo). Hosts: transparencia (SPA; su API `apitransparencia` está bloqueada y pide reCAPTCHA, no se usó),
www y implan responden; obras.hermosillo.gob.mx no resuelve. WebSearch no halló nada municipal útil.

**Resultado**: 10 filas en `docs/evaluacion/referencias_m2.csv` (9 tramos de 7 vías prioritarias: Reforma, Quijada, Gaxiola, Mazatán, Quiroga cuerpo
oriente, Gastón Madrid, García Morales; Benito Juárez dudosa). Zips en `data/licitaciones/municipio/` (fuera de git).
Escaneadas 139 licitaciones de pavimentación/recarpeteo; los catálogos 2017-2022 traen m² limpios (riego de liga = fresado = trazo = área recarpeteada).

**Reservas**
- Son cantidades de **proyecto contratado**, no área ejecutada ni medida; si incluyen bocacalles no se puede verificar (columna `no_verificado`).
- El portal liga zips que no corresponden a la licitación (p. ej. OP-38-2020 apunta a un catálogo de 2025); solo se usaron catálogos cuyo nombre/hoja coincide con la calle.
- Catálogos 2024-2026 vienen por sección con concepto "trazo" y mezclados con redes de agua; no se usaron.
- Hay más tramos recarpeteados no prioritarios (Periférico Norte 17,310 m²; 12 de Octubre 30,000 m²; Joaquín Durán 20,332 m²) sin registrar.

**Siguiente paso**: comparar estos m² con el motor v8 recortado a cada tramo (`scripts/licitaciones_cruce.py`); Gaxiola, Reforma y García Morales (2 cuerpos) son los de mayor valor.
