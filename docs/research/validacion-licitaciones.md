# Validación con catálogos de licitación municipales (2017-2022) — 2026-12-04

## 0. Partición AJUSTE/PRUEBA (congelada ANTES de calcular cualquier error)
Unidad = vía (no tramo). Universo primario = vías con catálogo municipal de recarpeteo/riego sobre pavimento existente
y m² por tramo de-a: Colosio (2018, contrato CompraNet 1938233), García Morales, Quiroga, Gaxiola, Gastón Madrid,
Quijada, Reforma (7 vías). Mazatán (pavimentación nueva 2019, posterior a la imagen 2010) y Juárez (solo riego de
liga; equivalencia de nombre no confirmada) quedan fuera de la partición como SENSIBILIDAD (no entran al ajuste ni a
la prueba). Filas de prensa: excluidas.
Regla: Colosio fijo en PRUEBA; las otras 6 vías ordenadas alfabéticamente y barajadas con `random.Random(20261204)`;
las 3 primeras = AJUSTE, las 3 últimas = PRUEBA.
- AJUSTE (3 vías): Calle Gastón Madrid, Calle Quijada (2 tramos), Boulevard Quiroga.
- PRUEBA (4 vías): Blvd. Colosio, Boulevard García Morales (2 cuerpos), Calle Leandro P. Gaxiola, Calle Reforma.
Esta partición no se cambia tras ver errores (se reproduce en `scripts/validacion_licitaciones.py::particion`).
