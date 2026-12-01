"""Datos Overpass sintéticos (sin red) construidos en UTM y devueltos en WGS84."""

from platinus import geo

X0, Y0 = 500_000.0, 3_220_000.0  # UTM 12N, zona de Hermosillo


def _geometria(xy):
    return [{"lat": lat, "lon": lon} for lon, lat in (geo.punto_a_wgs84(x, y) for x, y in xy)]


def way_geom(id_, nodos, xy, **tags):
    return {"type": "way", "id": id_, "nodes": nodos, "tags": tags, "geometry": _geometria(xy)}


def way_cruce(id_, nodos, **tags):
    return {"type": "way", "id": id_, "nodes": nodos, "tags": tags}


def bulevar_con_camellon() -> dict:
    """Dos calzadas oneway de 1000 m separadas 20 m eje a eje (camellón), más dos calles de cruce."""
    este = [(X0 + 100 * i, Y0 + 10) for i in range(11)]
    oeste = [(X0 + 1000 - 100 * i, Y0 - 10) for i in range(11)]
    base = {"highway": "primary", "name": "Bulevar Prueba", "oneway": "yes", "width": "7"}
    return {
        "osm3s": {"timestamp_osm_base": "2026-01-01T00:00:00Z"},
        "elements": [
            way_geom(1, list(range(1, 12)), este, surface="asphalt", **base),
            way_geom(2, list(range(101, 112)), oeste, surface="paved", **base),
            way_geom(3, [1, 2], este[:2], highway="primary", name="Calle Otra Prueba", surface="asphalt"),
            way_cruce(10, [111, 1, 900], highway="secondary", name="Calle Inicio"),
            way_cruce(11, [11, 101, 901], highway="secondary", name="Calle Fin"),
            way_cruce(12, [6, 902], highway="footway", name="Andador Peatonal"),
        ],
    }


def parque_sobre_primeros_100m() -> dict:
    x0, x1, y0, y1 = X0 - 20, X0 + 100, Y0 - 30, Y0 + 30
    anillo = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return {"elements": [way_geom(500, [1, 2, 3, 4, 1], anillo, leisure="park")]}


def fetch_falso(query: str) -> dict:
    if "area:highway" in query:
        return parque_sobre_primeros_100m()
    return bulevar_con_camellon()
