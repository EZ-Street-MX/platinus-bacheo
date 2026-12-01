"""Exclusiones v1 desde OSM (METODOLOGIA §4): area:highway, pasto, parques, isletas peatonales."""

from collections.abc import Callable

from shapely.geometry import LineString, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import polygonize, unary_union

from . import config, geo, overpass

TIPOS = ("area:highway", "landuse=grass", "leisure=park", "isleta")


def consulta(bbox_wgs: tuple[float, float, float, float]) -> str:
    """bbox_wgs = (sur, oeste, norte, este)."""
    b = ",".join(f"{v:.6f}" for v in bbox_wgs)
    return (
        "[out:json][timeout:120];("
        f'way["area:highway"]({b});'
        f'way["landuse"="grass"]({b});'
        f'way["leisure"="park"]({b});'
        f'way["area"="yes"]["highway"~"^(pedestrian|footway)$"]({b});'
        f'relation["type"="multipolygon"]["area:highway"]({b});'
        f'relation["type"="multipolygon"]["landuse"="grass"]({b});'
        f'relation["type"="multipolygon"]["leisure"="park"]({b});'
        ");out body geom;"
    )


def tipo_de(tags: dict) -> str:
    if "area:highway" in tags:
        return "area:highway"
    if tags.get("landuse") == "grass":
        return "landuse=grass"
    if tags.get("leisure") == "park":
        return "leisure=park"
    return "isleta"


def _coords(geometria: list[dict]) -> list[tuple[float, float]]:
    return geo.a_utm([p["lon"] for p in geometria], [p["lat"] for p in geometria])


def _poligono_way(el: dict) -> BaseGeometry | None:
    xy = _coords(el.get("geometry", []))
    if len(xy) < 4 or xy[0] != xy[-1]:
        return None
    return Polygon(xy).buffer(0)


def _poligono_relacion(el: dict) -> BaseGeometry | None:
    """Multipolígono: anillos de miembros outer menos inner (unidos con polygonize)."""

    def anillos(rol: str) -> BaseGeometry:
        lineas = [
            LineString(_coords(m["geometry"]))
            for m in el.get("members", [])
            if m.get("type") == "way" and m.get("role") == rol and len(m.get("geometry") or []) >= 2
        ]
        return unary_union(list(polygonize(unary_union(lineas)))) if lineas else Polygon()

    poligono = anillos("outer").difference(anillos("inner"))
    return None if poligono.is_empty else poligono


def parsear(data: dict) -> dict[str, BaseGeometry]:
    """Unión UTM por tipo de exclusión."""
    por_tipo: dict[str, list[BaseGeometry]] = {t: [] for t in TIPOS}
    for el in data.get("elements", []):
        if el.get("type") == "way":
            g = _poligono_way(el)
        elif el.get("type") == "relation":
            g = _poligono_relacion(el)
        else:
            continue
        if g is not None and not g.is_empty:
            por_tipo[tipo_de(el.get("tags", {}))].append(g)
    return {t: unary_union(gs) if gs else Polygon() for t, gs in por_tipo.items()}


def obtener(
    bbox_utm: tuple[float, float, float, float], fetch: Callable[[str], dict] = overpass.fetch
) -> dict[str, BaseGeometry]:
    """bbox_utm = (xmin, ymin, xmax, ymax); se amplía MARGEN_EXCLUSIONES_M."""
    m = config.MARGEN_EXCLUSIONES_M
    xmin, ymin, xmax, ymax = bbox_utm
    (oeste, sur), (este, norte) = (
        geo.punto_a_wgs84(xmin - m, ymin - m),
        geo.punto_a_wgs84(xmax + m, ymax + m),
    )
    return parsear(fetch(consulta((sur, oeste, norte, este))))
