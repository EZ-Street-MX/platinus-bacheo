# Hermosillo completo — estimación cartográfica (OSM, 2026-12-01)

**Método:** índice OSM local (snapshot 2026-11-19, © OpenStreetMap contributors, ODbL), vías troncales/primarias/secundarias/
terciarias con nombre dentro de `config.BBOX_CIUDAD` (incluye tramos de carreteras dentro del área). Anchos = `lanes`/`width`
OSM × ancho de carril NOM-004 (supuesto). **No es medición por imagen; sin validación.**

| Concepto | Valor |
|---|---|
| Vialidades únicas (variantes fusionadas) | 212 |
| Longitud de corredores | 774.5 km |
| Superficie bruta de rodamiento | 9,679,161 m² |
| Asfalto confirmado (surface=asphalt) | 3,437,768 m² (rango 2,997,846–3,873,045) |
| Material no confirmado | 6,023,364 m² |
| Concreto (OSM) | 208,498 m² |
| Traslape entre vialidades (cruces) | 92,220 m² |

Tabla por vialidad: `hermosillo_cartografico.csv`. No encontrada: Calle H.

> **Advertencia (2026-12-01):** en el único tramo con imagen (Periférico Sur, ortofoto OAM), el modo estimado
> (carriles OSM × ancho de carril) quedó **−49.6 %** respecto a la medición por imagen (`docs/evaluacion/hibrido.md`):
> OSM registra 2 carriles por sentido en una calzada mucho más ancha. Estas cifras de ciudad pueden estar
> **sustancialmente subestimadas**; usar el modo híbrido (puntos de control) para cualquier dato de obra.
