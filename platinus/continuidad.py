"""Continuidad de calzada (v10x2, bandera PLATINUS_CONTINUIDAD; docs/research/continuidad-franjas.md).

Una franja incierta por `fallo_algoritmo` (cota saturada o corte de interpolación) entre tramos medidos
de la MISMA calzada no es una interrupción real de la calle: se reclasifica a `inferido_continuidad` SOLO el
área de un puente entre los bordes vecinos. Se evalúa POR LADO (izq./der. de forma independiente):
- semianchos vecinos (antes/después) difieren <= CONT_DIF_ANCHO_M: interpolación lineal; si difieren más pero
  <= CONT_DIF_ANCHO_MAX_M: puente conservador con el semiancho MENOR (el sobrante sigue incierto); si no, no.
- vecino saturado (el asfalto medido también toca la cota): su estación se suma a la franja (cadena); solo
  se rellena si la longitud TOTAL sin vecino medido es <= CONT_LARGO_MAX_M. Lo rellenado nunca es vecino.
- una estación con borde de imagen fiable (`bordes`, estado 0) en ese lado corta la franja y es vecino: así
  un tramo largo se recorta en ese borde; sin borde fiable, un tramo > CONT_LARGO_MAX_M sigue incierto.
Sigue incierta si hay nodo de intersección cerca, otra vía OSM u otra calzada objetivo, camellón (no-pavimento
alargado y paralelo al eje) o no-pavimento compacto grande (concreto) en el puente. Las manchas compactas
pequeñas (sombra, árbol, vehículo, ruido) no la frenan: se descuentan. Sin IA ni datos manuales.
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


def _vecinos(gap, valido, a0, a1, nv):
    """Estaciones no-franja contiguas válidas antes de a0 y después de a1 (hasta nv, de cerca a lejos)."""
    n = len(gap)
    antes, despues = [], []
    i = a0 - 1
    while i >= 0 and not gap[i] and valido[i] and len(antes) < nv:
        antes.append(i)
        i -= 1
    i = a1 + 1
    while i < n and not gap[i] and valido[i] and len(despues) < nv:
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


def _anchos_borde(res, via_id, linea, pos, nor, paso, cota):
    """Semiancho (m) de los bordes de imagen FIABLES (estado 0) por estación y lado: array (n, 2) con NaN."""
    out = np.full((len(pos), 2), np.nan)
    for vid, lado, estado, ln in res.get("bordes") or []:
        if vid != via_id or estado != 0 or ln is None or ln.is_empty:
            continue
        k = 0 if lado == "izq" else 1
        xy = shapely.get_coordinates(ln)
        loc = shapely.line_locate_point(linea, shapely.points(xy))
        idx = np.clip((loc // paso).astype(int), 0, len(pos) - 1)
        w = ((xy - pos[idx]) * nor[idx]).sum(1) * (1.0, -1.0)[k]
        for i, x in zip(idx, w, strict=True):
            if 0.5 <= x < cota - 0.1:
                out[i, k] = x
    return out


def aplicar(
    res,
    vias,
    *,
    topologia=None,
    nopav=None,
    otras_vias=None,
    diag: Counter | None = None,
    registro: list | None = None,
    manzanas=None,
) -> dict:
    """Rellena franjas inciertas cortas entre tramos medidos consistentes de la misma calzada (in situ).

    res: salida de `contexto.reconstruir` (usa `zonas_via`, `incierto_causas`, `bordes`). vias: [(id, ln, c)].
    diag: contador opcional {motivo: m² candidatos por lado} (ok / largo / ancho_distinto / cruce / ...).
    manzanas: unión de las manzanas MGN contraídas (derecho de vía = espacio entre manzanas), UTM. El puente
    nunca entra en ella y los semianchos vecinos se miden recortados por ella. None = sin datos: la regla
    sigue igual pero lo rellenado se cuenta aparte (`ok_sin_manzana`).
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
    partes = []
    for i, g in cand:
        partes += [(i, p) for p in shapely.get_parts(g) if isinstance(p, Polygon) and not p.is_empty]
    ids = [v for v, ln, _ in vias if ln is not None and v in zonas]
    asign: dict = {v: [] for v in ids}
    for i, p in partes:
        sol = {v: p.intersection(zonas[v]).area for v in ids if p.intersects(zonas[v])}
        if not sol or sum(sol.values()) <= 0:
            continue
        v = max(sol, key=sol.get)
        if sum(1 for a in sol.values() if a > 0.1 * p.area) > 1:  # calzadas solapadas: identidad ambigua
            diag["calzadas_solapadas"] += p.area
            continue
        asign[v].append((i, p))
    otras = list(otras_vias or [])
    fills = []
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
        if manzanas is not None and not manzanas.is_empty and not loc.is_empty:
            loc = loc.difference(manzanas)  # semiancho base = el recortado por manzana
        if loc.is_empty:
            continue
        nv = max(2, int(round(config.CONT_VENTANA_M / paso)))
        # anchos medidos solo cerca de las franjas (cadena de saturados y vecinos caben en la ventana)
        d = (
            int(
                math.ceil(
                    max(config.CONT_LARGO_MAX_M + config.CONT_VENTANA_M, config.CONT_MEDIANA_VENTANA_M) / paso
                )
            )
            + 2
        )
        cerca = np.convolve(gap.astype(int), np.ones(2 * d + 1, int), mode="full")[d : d + n] > 0
        W = np.full((n, 2), np.nan)
        idx = np.flatnonzero(cerca)
        W[idx] = _anchos(pos, nor, idx, cota, loc)
        E = _anchos_borde(res, via_id, linea, pos, nor, paso, cota)
        partes_via = [p for _, p in asign[via_id]]
        arbol_c = shapely.STRtree(partes_via)
        union_via = unary_union(partes_via)
        otras_geo = [ln.buffer(w) for ln, w in otras] + [
            ln2.buffer(c2) for v2, ln2, c2 in vias if v2 != via_id and ln2 is not None
        ]
        valido0 = np.isfinite(W[:, 0]) & (np.nan_to_num(W[:, 0]) + np.nan_to_num(W[:, 1]) >= 1.0)
        for k in (0, 1):
            tiene_borde = np.isfinite(E[:, k])
            valido = valido0 | tiene_borde
            wk = np.where(tiene_borde, E[:, k], W[:, k])  # el borde de imagen fiable manda
            sat = np.isfinite(W[:, k]) & (wk >= cota - 0.1) & ~tiene_borde
            gapk = (gap | sat) & ~tiene_borde
            signo = (1.0, -1.0)[k]
            i = 0
            while i < n:
                if not gapk[i]:
                    i += 1
                    continue
                j = i
                while j + 1 < n and gapk[j + 1]:
                    j += 1
                a0, a1 = i, j
                i = j + 1
                if not gap[a0 : a1 + 1].any():
                    continue  # saturado medido sin franja incierta: nada que rellenar
                info: dict = {"lado": k}
                lado_q = _quads(pos, t, nor, paso, a0, a1, np.full(a1 - a0 + 1, cota + 1.0), signo)
                zona_q = _poligonos(unary_union(lado_q).buffer(0.05))
                area_run = sum(
                    partes_via[int(m)].intersection(zona_q).area
                    for m in arbol_c.query(zona_q, predicate="intersects")
                )
                if area_run <= 0:
                    continue
                # mediana del semiancho MEDIDO de este lado (±CONT_MEDIANA_VENTANA_M, sin saturados)
                dv = int(round(config.CONT_MEDIANA_VENTANA_M / paso))
                lo, hi = max(0, a0 - dv), min(n, a1 + dv + 1)
                ms = np.isfinite(W[lo:hi, k]) & ~gap[lo:hi] & ~sat[lo:hi] & (wk[lo:hi] >= 0.5)
                mediana = (
                    (float(np.median(wk[lo:hi][ms])), float(ms.sum() * paso)) if ms.any() else (0.0, 0.0)
                )
                motivo = _evaluar_lado(
                    linea, cota, pos, t, nor, paso, gapk, valido, wk, k, a0, a1, nv, topologia,
                    otras_geo, arbol_np, piezas_np, info, mediana,
                )  # fmt: skip
                if registro is not None:
                    ok = "ok" if not isinstance(motivo, str) else motivo
                    registro.append(
                        {"via": via_id, "x": float(pos[a0, 0]), "y": float(pos[a0, 1]), "n": a1 - a0 + 1,
                         "area": round(area_run, 1), "motivo": ok, **info}
                    )  # fmt: skip
                if isinstance(motivo, str):
                    diag[motivo] += area_run
                    continue
                relleno = _poligonos(motivo.intersection(union_via))
                if relleno.is_empty or relleno.area <= 0:
                    continue
                if manzanas is not None and not manzanas.is_empty:
                    relleno = _poligonos(relleno.difference(manzanas))  # nunca dentro de una manzana
                    if relleno.is_empty or relleno.area <= 0:
                        diag["recortado_por_manzana"] += 1
                        continue
                elif manzanas is None:
                    diag["ok_sin_manzana"] += relleno.area
                diag["ok"] += relleno.area
                diag["ok_n"] += 1
                if info.get("limitado_mediana"):
                    diag["ok_limitado_mediana"] += relleno.area
                if info.get("modo") == "menor":
                    diag["ok_ancho_menor"] += relleno.area
                if info.get("cadena_sat"):
                    diag["ok_cadena_saturada"] += relleno.area
                fills.append(relleno)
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


def _quads(pos, t, nor, paso, a0, a1, w, signo):
    """Medias tiras (un lado) de las estaciones a0..a1 con semiancho w (array)."""
    hp = paso / 2
    out = []
    for m, j in enumerate(range(a0, a1 + 1)):
        pi, ti, ni = pos[j], t[j], nor[j]
        q = Polygon([pi - ti * hp, pi + ti * hp, pi + signo * ni * w[m] + ti * hp,
                     pi + signo * ni * w[m] - ti * hp])  # fmt: skip
        if q.is_valid and q.area > 0:
            out.append(q)
    return out or [Polygon()]


def _evaluar_lado(
    linea, cota, pos, t, nor, paso, gapk, valido, wk, k, a0, a1, nv, topologia, otras_geo, arbol_np,
    piezas_np, info, mediana=None,
):  # fmt: skip
    """Puente (Polygon) de un lado para la franja a0..a1, o el motivo de rechazo (str)."""
    largo = (a1 - a0 + 1) * paso
    info["largo_m"] = round(largo, 1)
    if largo > config.CONT_LARGO_MAX_M + 1e-6:
        return "largo"
    antes, despues = _vecinos(gapk, valido, a0, a1, nv)
    info.update(nantes=len(antes), ndesp=len(despues), cota=round(cota, 1))
    if len(antes) < 2 or len(despues) < 2:
        return "sin_vecino"
    wa, wb = float(np.median(wk[antes])), float(np.median(wk[despues]))
    info.update(wa=round(wa, 1), wb=round(wb, 1))
    if min(wa, wb) < 0.5:
        return "sin_vecino"  # ese lado no tiene borde medido en un extremo: nada que interpolar
    if max(wa, wb) >= cota - 0.1:
        return "vecino_saturado"
    dif = abs(wa - wb)
    if dif > config.CONT_DIF_ANCHO_MAX_M:
        return "ancho_distinto"
    i0, i1 = antes[0], despues[0]
    if dif > config.CONT_DIF_ANCHO_M:  # puente conservador: el semiancho menor de los dos vecinos
        w = np.full(a1 - a0 + 1, min(wa, wb))
        info["modo"] = "menor"
    else:
        w = np.array([wa + (j - i0) / max(i1 - i0, 1) * (wb - wa) for j in range(a0, a1 + 1)])
    if (
        mediana is not None
    ):  # el puente no supera la mediana del semiancho medido de ese lado (ventana ±150 m)
        med, medido_m = mediana
        info.update(mediana=round(med, 1), medido_ventana_m=round(medido_m, 1))
        if medido_m < config.CONT_MEDIDO_MIN_M:
            return "sin_medido_ventana"
        if (w > med).any():
            info["limitado_mediana"] = True
        w = np.minimum(w, med)
    info["cadena_sat"] = bool((wk[a0 : a1 + 1] >= cota - 0.1).any())
    tramo = (
        LineString(pos[a0 : a1 + 1]) if a1 > a0 else linea.interpolate(linea.project(shapely.Point(pos[a0])))
    )
    zona = tramo.buffer(cota + 2.0 * paso)
    for pt in topologia or ():
        if zona.distance(pt) <= 0.0:
            return "cruce"
    signo = (1.0, -1.0)[k]
    puente = _poligonos(unary_union(_quads(pos, t, nor, paso, a0, a1, w, signo)).buffer(0.05))
    if puente.is_empty:
        return "vacio"
    if any(g.intersects(puente) for g in otras_geo):
        return "otra_via"
    if arbol_np is not None:
        quitar = []
        m = min(a1, a0 + (a1 - a0) // 2)
        for idx in arbol_np.query(puente, predicate="intersects"):
            pieza = piezas_np[int(idx)]
            if _es_camellon(pieza, t[m]):
                return "camellon"
            if pieza.intersection(puente).area > config.CONT_MANCHA_MAX_M2:
                return "concreto"
            quitar.append(pieza)
        if quitar:
            puente = _poligonos(puente.difference(unary_union(quitar)))
    return puente
