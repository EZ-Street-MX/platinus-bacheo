"""Máscara de clases -> polígonos UTM, deduplicación entre vialidades y salidas (#9)."""

from __future__ import annotations

import numpy as np
import shapely
from rasterio import features
from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.validation import make_valid

from . import geo


def _limpiar(geom: BaseGeometry, area_min_m2: float) -> BaseGeometry:
    """Quita astillas (partes y huecos con área < area_min_m2)."""
    partes = []
    for p in shapely.get_parts(geom):
        if not isinstance(p, Polygon) or p.area < area_min_m2:
            continue
        huecos = [h for h in p.interiors if Polygon(h).area >= area_min_m2]
        partes.append(Polygon(p.exterior, huecos))
    if not partes:
        return Polygon()
    return partes[0] if len(partes) == 1 else MultiPolygon(partes)


def a_poligonos(
    clases: np.ndarray, transform, *, gsd_m: float, area_min_m2: float = 2.0
) -> dict[int, BaseGeometry]:
    """Polígonos UTM por clase presente (incluye 0 si existe); simplify < gsd_m; válidos y sin astillas."""
    out: dict[int, BaseGeometry] = {}
    for k in np.unique(clases):
        mascara = clases == k
        formas = [
            shape(g)
            for g, _ in features.shapes(
                mascara.astype(np.uint8), mask=mascara, transform=transform, connectivity=4
            )
        ]
        if not formas:
            continue
        geom = unary_union(formas).simplify(gsd_m * 0.5, preserve_topology=True)
        geom = geo.solo_poligonos(make_valid(geom))
        geom = geo.solo_poligonos(make_valid(_limpiar(geom, area_min_m2)))
        if not geom.is_empty:
            out[int(k)] = geom
    return out


def deduplicar(
    por_vialidad: list[dict[int, BaseGeometry]],
) -> tuple[list[dict[int, BaseGeometry]], list[float]]:
    """El área compartida se asigna a la primera vialidad.

    Devuelve (geometrías sin solape, compartida_m2[i] = área que la vialidad i cedió a vialidades previas).
    """
    vistos: dict[int, BaseGeometry] = {}
    resultado, compartida = [], []
    for clases in por_vialidad:
        nuevo, cedida = {}, 0.0
        for k, g in clases.items():
            previo = vistos.get(k)
            if previo is not None and not previo.is_empty:
                cedida += g.intersection(previo).area
                g = geo.solo_poligonos(make_valid(g.difference(previo)))
            nuevo[k] = g
            vistos[k] = g if previo is None else unary_union([previo, g])
        resultado.append(nuevo)
        compartida.append(float(cedida))
    return resultado, compartida


def area_por_clase(polis: dict[int, BaseGeometry]) -> dict[int, float]:
    return {k: float(g.area) for k, g in polis.items()}


def a_geojson(polis: dict[int, BaseGeometry], clase: int) -> dict | None:
    """GeoJSON WGS84 de una clase (None si no existe)."""
    return geo.a_geojson(polis.get(clase))
