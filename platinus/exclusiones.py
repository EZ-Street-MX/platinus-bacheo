"""Exclusiones v1 desde OSM (METODOLOGIA §4): area:highway, pasto, parques, isletas peatonales."""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from shapely import from_wkb
from shapely.geometry import LineString, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import polygonize, unary_union

from . import config, geo, overpass

TIPOS = ("area:highway", "landuse=grass", "leisure=park", "isleta")


def consulta(poligonos_wgs: list[list[tuple[float, float]]]) -> str:
    """Filtro `poly` (lat lon ...) por polígono del corredor ampliado; más ligero que el bbox completo."""
    partes = []
    for anillo in poligonos_wgs:
        f = 'poly:"' + " ".join(f"{lat:.6f} {lon:.6f}" for lon, lat in anillo) + '"'
        partes += [
            f'way["area:highway"]({f});',
            f'way["landuse"="grass"]({f});',
            f'way["leisure"="park"]({f});',
            f'way["area"="yes"]["highway"~"^(pedestrian|footway)$"]({f});',
            f'relation["type"="multipolygon"]["area:highway"]({f});',
            f'relation["type"="multipolygon"]["landuse"="grass"]({f});',
            f'relation["type"="multipolygon"]["leisure"="park"]({f});',
        ]
    return "[out:json][timeout:90];(" + "".join(partes) + ");out body geom;"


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


def es_exclusion(tags) -> bool:
    return (
        "area:highway" in tags
        or tags.get("landuse") == "grass"
        or tags.get("leisure") == "park"
        or (tags.get("area") == "yes" and tags.get("highway") in {"pedestrian", "footway"})
    )


def poligono_osm(el: dict) -> BaseGeometry | None:
    if el.get("type") == "way":
        return _poligono_way(el)
    if el.get("type") == "relation":
        return _poligono_relacion(el)
    return None


def _union(por_tipo) -> dict[str, BaseGeometry]:
    return {t: unary_union(gs) if gs else Polygon() for t, gs in por_tipo.items()}


def parsear(data: dict) -> dict[str, BaseGeometry]:
    """Unión UTM por tipo de exclusión."""
    por_tipo: dict[str, list[BaseGeometry]] = {t: [] for t in TIPOS}
    for el in data.get("elements", []):
        g = poligono_osm(el)
        if g is not None and not g.is_empty:
            por_tipo[tipo_de(el.get("tags", {}))].append(g)
    return _union(por_tipo)


def indice_disponible(ruta: Path) -> bool:
    if not ruta.is_file():
        return False
    with closing(sqlite3.connect(ruta.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute("SELECT 1 FROM sqlite_master WHERE name='exclusiones_rtree'").fetchone() is not None


def buscar_local(corredor_utm: BaseGeometry, ruta: Path) -> dict[str, BaseGeometry]:
    """Busca candidatos por bbox UTM y devuelve los polígonos que tocan la zona ampliada."""
    por_tipo: dict[str, list[BaseGeometry]] = {t: [] for t in TIPOS}
    if corredor_utm.is_empty:
        return _union(por_tipo)
    zona = corredor_utm.buffer(config.MARGEN_EXCLUSIONES_M)
    xmin, ymin, xmax, ymax = zona.bounds
    with closing(sqlite3.connect(ruta.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        filas = db.execute(
            """SELECT tipo, wkb FROM exclusiones_rtree JOIN exclusiones USING (id)
               WHERE minx <= ? AND maxx >= ? AND miny <= ? AND maxy >= ?""",
            (xmax, xmin, ymax, ymin),
        )
        for tipo, wkb in filas:
            g = from_wkb(wkb)
            if g.intersects(zona):
                por_tipo[tipo].append(g)
    return _union(por_tipo)


def obtener(
    corredor_utm: BaseGeometry, fetch: Callable[..., dict] = overpass.fetch
) -> dict[str, BaseGeometry]:
    """Exclusiones OSM dentro del corredor ampliado MARGEN_EXCLUSIONES_M (simplificado a 10 m)."""
    zona = corredor_utm.buffer(config.MARGEN_EXCLUSIONES_M).simplify(10)
    anillos = []
    for poli in getattr(zona, "geoms", [zona]):
        anillos.append([geo.punto_a_wgs84(x, y) for x, y in poli.exterior.coords])
    q = consulta(anillos)
    if fetch is overpass.fetch:
        lim = {"timeout_s": config.TIMEOUT_EXCLUSIONES_S, "limite_total_s": config.LIMITE_EXCLUSIONES_S}
        return parsear(fetch(q, **lim))
    return parsear(fetch(q))
