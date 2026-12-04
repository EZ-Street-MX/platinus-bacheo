"""Utilidades geométricas: reproyección WGS84 <-> UTM y GeoJSON."""

import json

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from . import config

_IDA = Transformer.from_crs(config.CRS_GEO, config.CRS_CALCULO, always_xy=True)
_VUELTA = Transformer.from_crs(config.CRS_CALCULO, config.CRS_GEO, always_xy=True)


def a_utm(lons: list[float], lats: list[float]) -> list[tuple[float, float]]:
    xs, ys = _IDA.transform(lons, lats)
    return list(zip(xs, ys, strict=True))


def punto_a_wgs84(x: float, y: float) -> tuple[float, float]:
    """(lon, lat)."""
    return _VUELTA.transform(x, y)


def a_geojson(geom: BaseGeometry | None) -> dict | None:
    """Geometría UTM -> GeoJSON WGS84 (6 decimales); None si está vacía."""
    if geom is None or geom.is_empty:
        return None
    if geom.geom_type == "GeometryCollection":  # líneas/puntos residuales rompen make_valid (mixed-dimension)
        geom = solo_poligonos(geom)
        if geom.is_empty:
            return None
    wgs = shapely.transform(geom, lambda c: np.column_stack(_VUELTA.transform(c[:, 0], c[:, 1])))
    try:
        wgs = shapely.set_precision(wgs, 1e-6)
    except shapely.errors.GEOSException:  # geometría casi degenerada (p. ej. imagen muy ruidosa)
        try:
            wgs = shapely.make_valid(shapely.set_precision(wgs, 1e-6, mode="pointwise"))
        except shapely.errors.GEOSException:  # ni así: se conserva la geometría válida sin redondear
            pass  # to_geojson redondea a 6 decimales
    return json.loads(shapely.to_geojson(wgs))


def solo_poligonos(geom: BaseGeometry) -> BaseGeometry:
    """Descarta líneas/puntos residuales de operaciones booleanas."""
    partes = [p for p in shapely.get_parts(geom) if isinstance(p, Polygon) and not p.is_empty]
    if not partes:
        return Polygon()
    return partes[0] if len(partes) == 1 else MultiPolygon(partes)


def geometria_plana(gj: dict | None) -> dict | None:
    """GeoJSON de una categoría -> geometría GeoJSON: acepta geometría o FeatureCollection (diagnóstico)."""
    if not gj or gj.get("type") != "FeatureCollection":
        return gj
    partes = [shapely.geometry.shape(f["geometry"]) for f in gj.get("features", []) if f.get("geometry")]
    return shapely.geometry.mapping(shapely.union_all(partes)) if partes else None


def a_geojson_lote(geoms: list) -> list:
    """Equivale a [a_geojson(g) for g in geoms] con una sola reproyección/redondeo vectorizados."""
    out: list = [None] * len(geoms)
    idx = [
        i for i, g in enumerate(geoms)
        if g is not None and not g.is_empty and g.geom_type != "GeometryCollection"
    ]  # fmt: skip
    try:
        arr = np.empty(len(idx), object)
        arr[:] = [geoms[i] for i in idx]
        wgs = shapely.transform(arr, lambda c: np.column_stack(_VUELTA.transform(c[:, 0], c[:, 1])))
        wgs = shapely.set_precision(wgs, 1e-6)
        for i, w in zip(idx, wgs, strict=True):
            out[i] = json.loads(shapely.to_geojson(w))
    except shapely.errors.GEOSException:  # algún elemento degenerado: ruta individual con sus respaldos
        for i in idx:
            out[i] = a_geojson(geoms[i])
    conjunto = set(idx)
    for i, g in enumerate(geoms):
        if i not in conjunto and g is not None and not g.is_empty:
            out[i] = a_geojson(g)
    return out
