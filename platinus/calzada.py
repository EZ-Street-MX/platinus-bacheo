"""Ancho de calzada medido en la imagen: transectos perpendiculares al eje OSM.

Determinista, sin IA. Todos los parámetros (config.py) son heurísticos, calibrar con validación.
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely.geometry import Polygon
from shapely.ops import unary_union

from . import config, geo


def _tramos_radiales(pieza, ox: float, oy: float) -> list[tuple[float, float]]:
    out = []
    for p in shapely.get_parts(pieza):
        if p.is_empty or p.geom_type != "LineString":
            continue
        c = np.asarray(p.coords)
        d0 = math.hypot(c[0, 0] - ox, c[0, 1] - oy)
        d1 = math.hypot(c[-1, 0] - ox, c[-1, 1] - oy)
        out.append((min(d0, d1), max(d0, d1)))
    return sorted(out)


def _longitud_contigua(tramos: list[tuple[float, float]], hueco_m: float) -> float:
    if not tramos or tramos[0][0] > hueco_m:
        return 0.0
    ext = tramos[0][1]
    for d0, d1 in tramos[1:]:
        if d0 - ext > hueco_m:
            break
        ext = max(ext, d1)
    return ext


def _mediana_movil(w: np.ndarray, n: int) -> np.ndarray:
    h = max(1, n // 2)
    out = np.full(w.shape, np.nan)
    for i in range(len(w)):
        seg = w[max(0, i - h) : i + h + 1]
        if np.isfinite(seg).any():
            out[i] = np.nanmedian(seg)
    return out


def medir_calzada(asfalto, vias, gsd: float):
    """(asfalto de calzada, pavimento contiguo, resumen de anchos) para `vias` = [(id, LineString, cota_m)].

    cota_m = semiancho máximo (cota superior de seguridad). Por estación (cada PASO_TRANSECTO_M) y lado:
    longitud de asfalto contiguo desde el eje hasta el primer no-asfalto o la cota; tope local = mediana móvil
    (VENTANA_ANCHO_M) + TOLERANCIA_ANCHO_M. Calzada = unión de las tiras recortadas ∩ asfalto.
    """
    if asfalto is None or asfalto.is_empty:
        return asfalto, None, []
    paso = config.PASO_TRANSECTO_M
    n_vent = int(round(config.VENTANA_ANCHO_M / paso))
    tiras, resumen = [], []
    for via_id, linea, cota in vias:
        if linea is None or linea.length <= 0:
            continue
        local = asfalto.intersection(linea.buffer(cota + 1.0))
        if local.is_empty:
            continue
        n = max(1, math.ceil(linea.length / paso))
        paso_real = linea.length / n
        d = (np.arange(n) + 0.5) * paso_real
        pos = np.array([linea.interpolate(x).coords[0] for x in d])
        delta = min(1.0, paso_real / 2)
        a = np.array([linea.interpolate(max(0.0, x - delta)).coords[0] for x in d])
        b = np.array([linea.interpolate(min(linea.length, x + delta)).coords[0] for x in d])
        t = b - a
        t /= np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-9)[:, None]
        nor = np.column_stack([-t[:, 1], t[:, 0]])
        anchos = np.zeros((2, n))
        for k, signo in enumerate((1.0, -1.0)):
            fin = pos + signo * nor * cota
            lineas = shapely.linestrings(np.stack([pos, fin], axis=1))
            cortes = shapely.intersection(lineas, local)
            for i in range(n):
                tr = _tramos_radiales(cortes[i], pos[i, 0], pos[i, 1])
                anchos[k, i] = min(_longitud_contigua(tr, config.m_gsd(config.HUECO_MAX_M, gsd)), cota)
        valido = anchos.sum(0) > 0
        w = np.where(valido, anchos, np.nan)
        topes = [_mediana_movil(w[k], n_vent) + config.m_gsd(config.TOLERANCIA_ANCHO_M, gsd) for k in (0, 1)]
        wc = np.where(valido, np.minimum(anchos, np.where(np.isfinite(topes), topes, 0.0)), 0.0)
        for i in np.flatnonzero(valido):
            hp = paso_real / 2
            ti, ni, pi = t[i], nor[i], pos[i]
            esq = [
                pi + ni * wc[0, i] - ti * hp, pi + ni * wc[0, i] + ti * hp,
                pi - ni * wc[1, i] + ti * hp, pi - ni * wc[1, i] - ti * hp,
            ]  # fmt: skip
            tiras.append(Polygon(esq))
        tot = (wc[0] + wc[1])[valido]
        if tot.size:
            resumen.append({
                "via_id": via_id,
                "mediana_m": float(np.median(tot)),
                "p10_m": float(np.percentile(tot, 10)),
                "p90_m": float(np.percentile(tot, 90)),
                "estaciones": int(tot.size),
                "fuente": "medido en imagen (transectos); no es ancho OSM",
            })
    if not tiras:
        return Polygon(), asfalto, resumen  # sin transectos válidos: todo el asfalto es dudoso
    zona = unary_union(tiras).buffer(max(gsd, 0.05))
    calzada = geo.solo_poligonos(shapely.make_valid(asfalto.intersection(zona)))
    contiguo = geo.solo_poligonos(shapely.make_valid(asfalto.difference(zona)))
    return calzada, contiguo, resumen

