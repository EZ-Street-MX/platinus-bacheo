"""Límite de manzana (v9, bandera PLATINUS_LIMITE_MANZANA; docs/research/limite-manzanas.md).

El borde del polígono de manzana del Marco Geoestadístico INEGI 2020 es el límite de propiedad: el asfalto
medido/inferido a más de MARGEN_M DENTRO de una manzana es estacionamiento o frontal privado, no vialidad
pública → «excluido: dentro_manzana» (nunca medido). Sin el archivo de manzanas o sin geopandas no hace nada.
"""
from __future__ import annotations

import os

import shapely
from shapely.ops import unary_union

from . import config

MARGEN_M = 5.0  # fijado a priori (docs/research/limite-manzanas.md); NO ajustado a los datos de validación
RUTA_MANZANAS = config.DATA_DIR / "recientes" / "vector" / "hmo_26m.gpkg"
CLAVES = ("directo", "inferido_sombra", "inferido_vehiculo", "inferido_follaje")


def activo() -> bool:
    return os.getenv("PLATINUS_LIMITE_MANZANA", "0").strip().lower() in {"1", "true", "si", "sí", "on"}


def interior_manzanas(bbox, margen_m: float = MARGEN_M, ruta=None):
    """Unión de las manzanas urbanas contraídas `margen_m` dentro de `bbox` (UTM); None si no hay datos."""
    ruta = ruta or RUTA_MANZANAS
    if not ruta.is_file():
        return None
    try:
        import geopandas as gpd
    except ImportError:
        return None
    man = gpd.read_file(ruta, bbox=bbox)
    if "AMBITO" in man:
        man = man[man.AMBITO == "Urbana"]
    piezas = [g.buffer(-margen_m) for g in man.geometry]
    piezas = [g for g in piezas if not g.is_empty]
    return unary_union(piezas) if piezas else None


def aplicar(res: dict, *, interior=None) -> dict:
    """Mueve a `excluido` el asfalto (directo + inferido) dentro del interior de manzana (in situ)."""
    geos = [res[k] for k in CLAVES if res.get(k) is not None and not res[k].is_empty]
    if not geos:
        return res
    if interior is None:
        interior = interior_manzanas(unary_union(geos).bounds)
    if interior is None or interior.is_empty:
        return res
    fuera = []
    for k in CLAVES:
        g = res.get(k)
        if g is None or g.is_empty:
            continue
        dentro = g.intersection(interior)
        if dentro.is_empty or dentro.area <= 0:
            continue
        res[k] = g.difference(interior)
        fuera.append(dentro)
    if fuera:
        dentro = unary_union([f for f in fuera])
        dentro = shapely.make_valid(dentro) if not dentro.is_valid else dentro
        res["excluido"] = unary_union([res["excluido"], dentro])
        res["dentro_manzana_m2"] = float(dentro.area)
    return res
