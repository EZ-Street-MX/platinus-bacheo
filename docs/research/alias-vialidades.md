# Alias de vialidades prioritarias (issue #125)

Fecha: 2026-12-01. Fuente: `data/sonora.osm.pbf` + `data/indice_hermosillo.sqlite` (OSM, ODbL). Tabla: `platinus/alias.py` (v1).

## Boulevard Ganaderos (confianza baja)
- Sin `name`/`alt_name`/`old_name` con "Ganaderos" en el PBF de Sonora; Nominatim (3 consultas, vía `cached_fetch.sh`) devuelve `[]`.
- Único rastro: way 1143831877 (City Express) con `addr:street = "De los Ganaderos, Perisur"` (29.0381, -110.9382);
  ExpoGan/Unión Ganadera Regional usan `Periférico Oriente` nº 1000-1248.
- Vías vehiculares más cercanas: tramo MEX 16 de Periférico Oriente (ways 322148348, 28714829 y las calzadas sin nombre
  31701441, 28714828; ~0.7 km por sentido), a 0.3-0.6 km. Paseo de las Palmas (terciaria) a 0.15 km queda descartada: es acceso local.
- Alias por `way_ids` a esos 4 ways. **Es inferencia**, no coincidencia por nombre; confirmar con otra fuente digital
  (p. ej. datos abiertos municipales) antes de reportar cifras. Extensión real del bulevar: desconocida.

## Corredores cortos
| Vía | Hallazgo | Acción |
|---|---|---|
| Boulevard Real del Arco (0.95 km) | OSM la parte en `Avenida Real del Arco` (terciaria, 2.76 km) y `Real del Arco` (2 ways residenciales) y el motor elegía la menor | Alias a ambos nombres: 2.55 km |
| Boulevard Kino (1.81 km) | `Bulevard Eusebio Kino` (1.8 km) y way 28813692 `Boulevard Enrique Mazón López` (alt_name Eusebio Kino, MEX 15) son las dos calzadas | Alias suma la calzada contraria; km igual (1.81), cambian sentidos |
| Vado del Río (0.28 km) | Un solo way 277 m; continúa en way sin nombre 544911880 (468 m, residencial) y un enlace | Sin alias: no hay evidencia de que sea la misma vía |
| Nayarit (2.02 km) | Ways one-way terciarios 1775+431 m, el resto residenciales; extremos cruzan Rodríguez/Luis Encinas | Sin alias: no hay fragmentación por nombre |
| Av. Doctor Paliza (1.31 km) | Ya fusiona `Avenida Doctor Paliza`+`Doctor Paliza`; termina en Blvd. Solidaridad y Rosales | Sin alias |
