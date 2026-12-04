"""Continuidad de calzada (v10x, bandera PLATINUS_CONTINUIDAD; docs/research/continuidad-franjas.md).

Una franja incierta por `fallo_algoritmo` (cota saturada o corte de interpolación) entre tramos medidos
de la MISMA calzada, corta y con bordes vecinos consistentes, no es una interrupción real de la calle: se
reclasifica a `inferido_continuidad` SOLO el área del puente entre los bordes vecinos (interpolación lineal
del semiancho medido antes/después), nunca más ancho que el mayor de los vecinos. Sigue incierta si: es larga
(> CONT_LARGO_MAX_M), falta vecino medido en un extremo, los semianchos difieren (> CONT_DIF_ANCHO_M), hay un
nodo de intersección cerca, otra vía OSM u otra calzada objetivo en el puente, un camellón (no-pavimento
alargado y paralelo al eje) o un no-pavimento compacto grande (concreto). Las manchas compactas pequeñas
(sombra, árbol, vehículo, ruido) no la frenan: se descuentan del puente. Sin IA ni datos manuales.
"""

from __future__ import annotations

import math
from collections import Counter

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

from . import calzada, config

CLAVES_MEDIDAS = (
    "directo",
    "inferido_sombra",
    "inferido_vehiculo",
    "inferido_follaje",
    "inferido_continuidad",
)


def _poligonos(g):
    if g is None or g.is_empty:
        return Polygon()
    g = shapely.make_valid(g)
    return unary_union(
        [p for p in shapely.get_parts(g) if isinstance(p, Polygon) and not p.is_empty] or [Polygon()]
    )


def _estaciones(linea, paso):
    n = max(1, math.ceil(linea.length / paso))
    paso_real = linea.length / n
    d = (np.arange(n) + 0.5) * paso_real
    delta = min(1.0, paso_real / 2)
    pos = shapely.get_coordinates(shapely.line_interpolate_point(linea, d))
    a = shapely.get_coordinates(shapely.line_interpolate_point(linea, np.maximum(0.0, d - delta)))
    b = shapely.get_coordinates(shapely.line_interpolate_point(linea, np.minimum(linea.length, d + delta)))
    t = b - a
    t /= np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-9)[:, None]
    return pos, t, np.column_stack([-t[:, 1], t[:, 0]]), paso_real


def _anchos(pos, nor, idx, cota, medido):
    """Semiancho medido (contiguo desde el eje) de cada estación `idx`: array (len(idx), 2) [izq, der]."""
    out = np.zeros((len(idx), 2))
    ext = cota + 1.0
    for k, signo in enumerate((1.0, -1.0)):
        fin = pos[idx] + signo * nor[idx] * ext
        cortes = shapely.intersection(shapely.linestrings(np.stack([pos[idx], fin], axis=1)), medido)
        for m, i in enumerate(idx):
            tr = calzada._tramos_radiales(cortes[m], pos[i, 0], pos[i, 1])
            out[m, k] = min(calzada._longitud_contigua(tr, config.HUECO_MAX_M), ext)
    return out


def _cerrar_huecos(gap, max_est):
    """Une franjas separadas por <= max_est estaciones no-franja (tramo medido muy corto: no es vecino)."""
    n, i = len(gap), 0
    while i < n:
        if gap[i]:
            i += 1
            continue
        j = i
        while j < n and not gap[j]:
            j += 1
        if 0 < i and j < n and j - i <= max_est:
            gap[i:j] = True
        i = j


def _vecinos(gap, a0, a1, nv):
    """Índices de estaciones no-franja contiguas antes de a0 y después de a1 (hasta nv)."""
    n = len(gap)
    antes, despues = [], []
    i = a0 - 1
    while i >= 0 and not gap[i] and len(antes) < nv:
        antes.append(i)
        i -= 1
    i = a1 + 1
    while i < n and not gap[i] and len(despues) < nv:
        despues.append(i)
        i += 1
    return antes, despues


def _es_camellon(pieza, eje_t) -> bool:
    """Pieza alargada (largo/ancho) y paralela al eje, de largo >= CONT_CAMELLON_LARGO_M."""
    mrr = pieza.minimum_rotated_rectangle
    if mrr.is_empty or mrr.geom_type != "Polygon":
        return False
    c = np.asarray(mrr.exterior.coords)
    e1, e2 = c[1] - c[0], c[2] - c[1]
    largo_v, ancho_v = (e1, e2) if np.hypot(*e1) >= np.hypot(*e2) else (e2, e1)
    largo, ancho = float(np.hypot(*largo_v)), float(np.hypot(*ancho_v))
    if largo < config.CONT_CAMELLON_LARGO_M or largo / max(ancho, 1e-6) < config.CONT_CAMELLON_ALARGAMIENTO:
        return False
    cosang = abs(float(largo_v @ eje_t)) / max(largo, 1e-9)
    return math.degrees(math.acos(min(1.0, cosang))) <= config.CONT_CAMELLON_ANGULO_GRADOS


def aplicar(
    res,
    vias,
    *,
    topologia=None,
    nopav=None,
    otras_vias=None,
    diag: Counter | None = None,
    registro: list | None = None,
) -> dict:
    """Rellena franjas inciertas cortas entre tramos medidos consistentes de la misma calzada (in situ).

    res: salida de `contexto.reconstruir` (usa `zonas_via`, `incierto_causas`). vias: [(id, línea, cota)].
    diag: contador opcional {motivo: m² candidatos} (ok / largo / ancho_distinto / cruce / otra_via / ...).
    """
    diag = diag if diag is not None else Counter()
    causas = res.get("incierto_causas") or []
    zonas = res.get("zonas_via") or {}
    cand = [
        (i, g)
        for i, (c, _, g) in enumerate(causas)
        if c == "fallo_algoritmo" and g is not None and not g.is_empty
    ]
    if not cand or not zonas:
        return res
    medido = unary_union([res[k] for k in CLAVES_MEDIDAS if res.get(k) is not None and not res[k].is_empty])
    if medido.is_empty:
        return res
    nopav = nopav if nopav is not None else Polygon()
    piezas_np = [p for p in shapely.get_parts(nopav) if isinstance(p, Polygon) and not p.is_empty]
    arbol_np = shapely.STRtree(piezas_np) if piezas_np else None
    partes = []  # (índice de causa, parte poligonal)
    for i, g in cand:
        partes += [(i, p) for p in shapely.get_parts(g) if isinstance(p, Polygon) and not p.is_empty]
    ids = [v for v, ln, _ in vias if ln is not None and v in zonas]
    asign: dict = {v: [] for v in ids}
    for i, p in partes:
        sol = {v: p.intersection(zonas[v]).area for v in ids if p.intersects(zonas[v])}
        tot = sum(sol.values())
        if not sol or tot <= 0:
            continue
        v = max(sol, key=sol.get)
        if sum(1 for a in sol.values() if a > 0.1 * p.area) > 1:  # calzadas solapadas: identidad ambigua
            diag["calzadas_solapadas"] += p.area
            continue
        asign[v].append((i, p))
    otras = [(ln, w) for ln, w in (otras_vias or [])]
    fills, fill_idx = [], []
    for via_id, linea, cota in vias:
        if via_id not in asign or not asign[via_id] or linea is None:
            continue
        pos, t, nor, paso = _estaciones(linea, config.PASO_TRANSECTO_M)
        n = len(pos)
        gap = np.zeros(n, bool)
        for _, p in asign[via_id]:
            xy = shapely.get_coordinates(p.exterior)
            s = shapely.line_locate_point(linea, shapely.points(xy))
            a, b = int(np.floor(s.min() / paso)), int(np.floor(s.max() / paso))
            gap[max(0, a) : min(n - 1, b) + 1] = True
        _cerrar_huecos(gap, max(1, int(round(config.CONT_FUSION_M / paso))))
        loc = medido.intersection(linea.buffer(cota + 3.0))
        if loc.is_empty:
            continue
        nv = max(2, int(round(config.CONT_VENTANA_M / paso)))
        otras_geo = [ln.buffer(w) for ln, w in otras] + [
            ln2.buffer(c2) for v2, ln2, c2 in vias if v2 != via_id and ln2 is not None
        ]
        i = 0
        while i < n:
            if not gap[i]:
                i += 1
                continue
            j = i
            while j + 1 < n and gap[j + 1]:
                j += 1
            a0, a1 = i, j
            i = j + 1
            area_run = sum(
                p.area for _, p in asign[via_id] if a0 * paso <= linea.project(p.centroid) <= (a1 + 1) * paso
            )
            if area_run <= 0:
                continue
            info: dict = {}
            motivo = _evaluar(
                linea,
                cota,
                pos,
                t,
                nor,
                paso,
                gap,
                a0,
                a1,
                nv,
                loc,
                topologia,
                otras_geo,
                arbol_np,
                piezas_np,
                info,
            )
            if registro is not None:
                ok = "ok" if not isinstance(motivo, str) else motivo
                registro.append(
                    {"via": via_id, "x": float(pos[a0, 0]), "y": float(pos[a0, 1]), "n": a1 - a0 + 1,
                     "area": round(area_run, 1), "motivo": ok, **info}
                )  # fmt: skip
            if isinstance(motivo, str):
                diag[motivo] += area_run
                continue
            puente = motivo
            propias = [(k, p) for k, p in asign[via_id] if puente.intersects(p)]
            relleno = (
                _poligonos(puente.intersection(unary_union([p for _, p in propias])))
                if propias
                else Polygon()
            )
            if relleno.is_empty or relleno.area <= 0:
                continue
            diag["ok"] += relleno.area
            diag["ok_n"] += 1
            fills.append(relleno)
            fill_idx += [k for k, _ in propias]
    if not fills:
        return res
    fill = unary_union(fills)
    mds = [g for c, _, g in causas if c == "limite_fisico_mds" and g is not None and not g.is_empty]
    otros = [
        res[k]
        for k in ("directo", "inferido_sombra", "inferido_vehiculo", "inferido_follaje", "excluido")
        if res.get(k) is not None and not res[k].is_empty
    ]
    fill = _poligonos(fill.difference(unary_union(otros + mds)) if otros or mds else fill)
    fill = _poligonos(fill.buffer(-0.02).buffer(0.02))
    if fill.is_empty:
        return res
    prev = res.get("inferido_continuidad")
    res["inferido_continuidad"] = _poligonos(unary_union([prev, fill]) if prev is not None else fill)
    res["incierto"] = _poligonos(res["incierto"].difference(fill))
    nuevas = []
    for c, d, g in causas:
        if g is not None and not g.is_empty and g.intersects(fill):
            g = _poligonos(g.difference(fill))
            if g.is_empty:
                continue
        nuevas.append((c, d, g))
    res["incierto_causas"] = nuevas
    return res


def _evaluar(
    linea,
    cota,
    pos,
    t,
    nor,
    paso,
    gap,
    a0,
    a1,
    nv,
    medido,
    topologia,
    otras_geo,
    arbol_np,
    piezas_np,
    info=None,
):
    """Puente (Polygon) si la franja a0..a1 cumple la regla; si no, el motivo de rechazo (str)."""
    largo = (a1 - a0 + 1) * paso
    if largo > config.CONT_LARGO_MAX_M + 1e-6:
        return "largo"
    antes, despues = _vecinos(gap, a0, a1, nv)
    if info is not None:
        info.update(nantes=len(antes), ndesp=len(despues), cota=round(cota, 1))
    if len(antes) < 2 or len(despues) < 2:
        return "sin_vecino"
    wa = _anchos(pos, nor, np.array(antes), cota, medido)
    wb = _anchos(pos, nor, np.array(despues), cota, medido)
    va, vb = wa.sum(1) >= 1.0, wb.sum(1) >= 1.0
    if va.sum() < 2 or vb.sum() < 2:
        return "sin_vecino"
    wa, wb = np.median(wa[va], axis=0), np.median(wb[vb], axis=0)
    if info is not None:
        info.update(wa=[round(x, 1) for x in wa], wb=[round(x, 1) for x in wb])
    if max(wa.max(), wb.max()) >= cota - 0.1:
        return "vecino_saturado"
    if np.abs(wa - wb).max() > config.CONT_DIF_ANCHO_M:
        return "ancho_distinto"
    i0, i1 = antes[0], despues[0]  # estaciones vecinas inmediatas (extremos de la interpolación)
    tramo = (
        LineString(pos[a0 : a1 + 1]) if a1 > a0 else linea.interpolate(linea.project(shapely.Point(pos[a0])))
    )
    zona = tramo.buffer(cota + 2.0 * paso)
    for pt in topologia or ():
        if zona.distance(pt) <= 0.0:
            return "cruce"
    hp = paso / 2
    quads = []
    for j in range(a0, a1 + 1):
        f = (j - i0) / max(i1 - i0, 1)
        w = wa + f * (wb - wa)
        pi, ti, ni = pos[j], t[j], nor[j]
        quads.append(Polygon([pi + ni * w[0] - ti * hp, pi + ni * w[0] + ti * hp,
                              pi - ni * w[1] + ti * hp, pi - ni * w[1] - ti * hp]))  # fmt: skip
    puente = _poligonos(unary_union([q for q in quads if q.is_valid and q.area > 0]).buffer(0.05))
    if puente.is_empty:
        return "vacio"
    if any(g.intersects(puente) for g in otras_geo):
        return "otra_via"
    if arbol_np is not None:
        quitar = []
        k = min(a1, a0 + (a1 - a0) // 2)
        for idx in arbol_np.query(puente, predicate="intersects"):
            pieza = piezas_np[int(idx)]
            if _es_camellon(pieza, t[k]):
                return "camellon"
            if pieza.intersection(puente).area > config.CONT_MANCHA_MAX_M2:
                return "concreto"
            quitar.append(pieza)
        if quitar:
            puente = _poligonos(puente.difference(unary_union(quitar)))
    return puente
