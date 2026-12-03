"""Restricción física v7: el borde de calzada no pasa del primer edificio del MDS INEGI 1.5 m − 1 m.

Definición de «primer edificio» idéntica a docs/research/mds-refutacion.md (altura > 2.5 m sobre
terreno, ≥ 3 m a lo largo del perfil, sobre huella OSM/Microsoft con colchón de 3 m). El asfalto del
motor más allá del límite pasa a `incierto` (causa `limite_fisico_mds`; puede ser obra posterior a
2019 o error del MDS), salvo la parte cubierta por una huella de edificio, que pasa a `excluido`.
Sin MDS para la estación: sin efecto (v6).
El MDS deja de ser prueba independiente para el motor que lo usa.
Activo por defecto; desactivar: PLATINUS_MDS_LIMITE=0 (= v6).
"""

from __future__ import annotations

import json
import os

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree

from . import config, fuente_mds, techos

MARGEN_M = 1.0
COLCHON_HUELLA_M = 3.0
PASO_ESTACION_M = 5.0
EXTENSION_M = 40.0  # la franja prohibida se recorta además a la zona de la calzada
A_UTM = Transformer.from_crs(4326, config.CRS_CALCULO, always_xy=True)
_CACHE: dict = {}


def activo() -> bool:
    return os.getenv("PLATINUS_MDS_LIMITE", "1").strip().lower() in {"1", "true", "si", "sí", "on"}


def huellas_utm(bbox=None):
    """(STRtree, lista) de huellas OSM + Microsoft en UTM (filtradas por bbox si se da); None si no hay."""
    geos, _arbol = techos.huellas() or ([], None)
    out = list(geos)
    ruta = config.DATA_DIR / "huellas_ms" / "ms_hermosillo.geojson"
    if ruta.exists():
        for f in json.loads(ruta.read_text())["features"]:
            c = np.asarray(f["geometry"]["coordinates"][0])
            x, y = A_UTM.transform(c[:, 0], c[:, 1])
            out.append(Polygon(np.column_stack([x, y])))
    if bbox is not None:
        caja = shapely.box(*bbox)
        out = [g for g in out if g.intersects(caja)]
    return (STRtree(out), out) if out else None


def _recursos():
    if "r" not in _CACHE:
        sup = None
        if list(fuente_mds.carpeta().glob("superficie_*.tif")):
            sup = fuente_mds.Superficie.local()
        _CACHE["r"] = (sup, huellas_utm() if sup is not None else None)
    return _CACHE["r"]


def perfiles(sup, huellas, p, u, d_eje_xy):
    """Libre izq/der con edificio (primario) y con cualquier obstáculo alto. None si no evaluable."""
    n = np.array([-u[1], u[0]])
    zr = sup.mds_en(d_eje_xy[:, 0], d_eje_xy[:, 1])
    zref = float(np.nanmedian(zr)) if np.isfinite(zr).any() else np.nan
    s = np.arange(0.0, fuente_mds.RANGO_PERFIL_M + 1e-9, fuente_mds.PASO_PERFIL_M)
    res = []
    for lado in (1, -1):
        x, y = p[0] + lado * s * n[0], p[1] + lado * s * n[1]
        zs, zt = sup.mds_en(x, y), sup.mdt_en(x, y)
        h = fuente_mds.altura_sobre_terreno(zs, zt if np.isfinite(zt).any() else None, zref)
        edif = np.zeros(len(s), bool)
        if huellas is not None:
            idx = huellas.query(shapely.points(x, y), predicate="dwithin", distance=COLCHON_HUELLA_M)
            edif[np.unique(idx[0])] = True
        cualquiera = fuente_mds.semiancho_libre(s, h, np.ones(len(s), bool))
        res.append((fuente_mds.semiancho_libre(s, h, edif), cualquiera))
    return res


def franjas_prohibidas(linea, sup, huellas, zona=None, paso=PASO_ESTACION_M) -> list:
    """Franjas (UTM) más allá de libre − 1 m por estación y lado; solo donde hay MDS y edificio."""
    L = linea.length
    if L <= 0:
        return []
    out = []
    for d in np.arange(paso / 2, L + paso / 2, paso):
        d = min(d, L)
        pt = linea.interpolate(d)
        if not sup.cubre(pt.x, pt.y):
            continue
        q0, q1 = linea.interpolate(max(0, d - 5)), linea.interpolate(min(L, d + 5))
        u = np.array([q1.x - q0.x, q1.y - q0.y])
        if np.hypot(*u) < 1e-6:
            continue
        u /= np.hypot(*u)
        p, n = np.array([pt.x, pt.y]), np.array([-u[1], u[0]])
        ejp = [linea.interpolate(min(max(d + t, 0), L)) for t in range(-25, 26, 5)]
        eje = np.array([[q.x, q.y] for q in ejp])
        for lado, (edif, _cualq) in zip((1, -1), perfiles(sup, huellas, p, u, eje), strict=True):
            if edif is None or edif[1]:  # no evaluable o libre censurado: no restringe
                continue
            lim = max(0.0, edif[0] - MARGEN_M)
            h = u * (min(paso, L) / 2 + 0.05)
            a, b = p + lado * n * lim, p + lado * n * EXTENSION_M
            out.append(Polygon([tuple(a + h), tuple(b + h), tuple(b - h), tuple(a - h)]))
    if not out:
        return []
    f = unary_union(out)
    return [f.intersection(zona)] if zona is not None else [f]


def aplicar(res: dict, vias, *, recursos=None) -> dict:
    """Aplica el límite físico a `res` (salida de contexto.reconstruir). Devuelve res (modificado in situ)."""
    sup, huel = recursos or _recursos()
    if sup is None:
        return res
    zonas_via = res.get("zonas_via") or {}
    franjas = []
    for via_id, linea, _cota in vias:
        if linea is None or via_id not in zonas_via:
            continue
        franjas += franjas_prohibidas(linea, sup, huel[0] if huel else None, zonas_via[via_id])
    if not franjas:
        return res
    zf = unary_union(franjas)
    if zf.is_empty:
        return res
    huellas_zf = None
    if huel:
        idx = huel[0].query(zf, predicate="intersects")
        if len(idx):
            huellas_zf = unary_union([huel[1][i] for i in idx])
    nuevos_inc, nuevos_exc, causas = [], [], []
    for k in ("directo", "inferido_sombra", "inferido_vehiculo", "inferido_follaje"):
        g = res.get(k)
        if g is None or g.is_empty:
            continue
        fuera = g.intersection(zf)
        if fuera.is_empty or fuera.area <= 0:
            continue
        res[k] = g.difference(zf)
        cub = fuera.intersection(huellas_zf) if huellas_zf is not None else Polygon()
        inc = fuera.difference(huellas_zf) if huellas_zf is not None else fuera
        if not cub.is_empty:
            nuevos_exc.append(cub)
        if not inc.is_empty:
            nuevos_inc.append(inc)
            causas.append(("limite_fisico_mds", "mas_alla_del_primer_edificio:" + k, inc))
    if nuevos_inc:
        res["incierto"] = unary_union([res["incierto"], *nuevos_inc])
    if nuevos_exc:
        res["excluido"] = unary_union([res["excluido"], *nuevos_exc])
    res["incierto_causas"] = [*(res.get("incierto_causas") or []), *causas]
    return res
