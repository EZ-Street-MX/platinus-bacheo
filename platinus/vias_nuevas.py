"""Estimado reciente (NO medición 2010) para tramos que no se ven en la ortofoto 2010 (obra posterior).

Por tramo de 50 m (los de data/resultados/sentinel2): ancho Mapillary 2023+, indicio S2, ancho S2 por desmezcla
"integral menos fondo" (docs/research/poc-sentinel2.md; MAE ~6 m) y cota superior = derecho de vía MGN 2020.
Nunca se suma a "medido"; ancho sin evidencia no se inventa (solo cota).
"""

from __future__ import annotations

import numpy as np
from shapely import STRtree, voronoi_polygons
from shapely.geometry import LineString, MultiPoint, Point
from shapely.ops import unary_union

MAE_S2_M = 6.0  # error típico del ancho por desmezcla (PoC Periférico Sur, n=20); no es garantía
FONDO_DESDE_M = 28.0
SEMI_TRANSECTO_M = 40.0
ANCHO_MIN_FISICO_M = 3.0
MAX_DIST_TRAMO_M = 60.0
DETALLES = ("via_no_visible_en_imagen", "interrupcion_artificial:tramo_largo")


def repartir(poligono, tramos: list[LineString], max_dist: float = MAX_DIST_TRAMO_M):
    """Parte `poligono` (UTM) por tramo más cercano (Voronoi de puntos medios).
    Devuelve ([(índice_tramo, trozo)], resto_sin_tramo)."""
    if not tramos:
        return [], poligono
    mids = [t.interpolate(0.5, normalized=True) for t in tramos]
    if len(mids) == 1:
        celdas = [(0, poligono)]
    else:
        vor = voronoi_polygons(MultiPoint(mids), extend_to=poligono.buffer(10 * max_dist))
        arbol = STRtree(list(vor.geoms))
        celdas = []
        for i, m in enumerate(mids):
            j = int(arbol.query(m, predicate="within")[0])
            celdas.append((i, vor.geoms[j].intersection(poligono)))
    out, resto = [], []
    for i, g in celdas:
        if g.is_empty or g.area < 0.5:
            continue
        cerca = g.intersection(tramos[i].buffer(max_dist))
        lejos = g.difference(cerca)
        if cerca.area >= 0.5:
            out.append((i, cerca))
        if lejos.area >= 0.5:
            resto.append(lejos)
    return out, (unary_union(resto) if resto else poligono.buffer(0).difference(poligono))


def fraccion_asfalto(pix: np.ndarray, endm: np.ndarray, peso: float = 10.0) -> np.ndarray:
    """NNLS con suma-a-1 por píxel. pix (N,b); endm (k,b) con asfalto en la fila 0. Devuelve (N,)."""
    from scipy.optimize import nnls

    A = np.vstack([endm.T, peso * np.ones(endm.shape[0])])
    out = np.full(len(pix), np.nan)
    for i, p in enumerate(pix):
        if np.all(np.isfinite(p)):
            out[i] = nnls(A, np.append(p, peso))[0][0]
    return out


def ancho_integral_menos_fondo(offs: np.ndarray, frac: np.ndarray, fondo_desde: float = FONDO_DESDE_M) -> float | None:
    """Σ(f − f_fondo)·Δoff en m, con f_fondo = media de f en |off| >= fondo_desde. None si faltan datos."""
    ok = np.isfinite(frac)
    bg = ok & (np.abs(offs) >= fondo_desde)
    if ok.sum() < 10 or bg.sum() < 4:
        return None
    paso = float(np.median(np.diff(np.sort(offs))))
    return float(max(0.0, np.sum(frac[ok] - frac[bg].mean()) * paso))


class AnchoS2:
    """Ancho por desmezcla sobre un compuesto S2 (bandas en orden de `bandas`, reflectancia 0-1)."""

    def __init__(self, cubo: np.ndarray, x0: float, y1: float, endm: np.ndarray, res: float = 10.0):
        self.cubo, self.x0, self.y1, self.endm, self.res = cubo, x0, y1, endm, res
        self.h, self.w = cubo.shape[1:]

    def _pix(self, x, y):
        c, r = ((x - self.x0) / self.res).astype(int), ((self.y1 - y) / self.res).astype(int)
        ok = (c >= 0) & (c < self.w) & (r >= 0) & (r < self.h)
        v = np.full((len(x), self.cubo.shape[0]), np.nan)
        v[ok] = self.cubo[:, r[ok], c[ok]].T
        return v

    def ancho(self, linea: LineString, paso_est: float = 10.0) -> dict | None:
        offs = np.arange(-SEMI_TRANSECTO_M, SEMI_TRANSECTO_M + 1, 2.0)
        ws, f_eje = [], []
        for s in np.arange(paso_est / 2, linea.length, paso_est):
            a, b = linea.interpolate(max(s - 3, 0)), linea.interpolate(min(s + 3, linea.length))
            t = np.array([b.x - a.x, b.y - a.y])
            if np.hypot(*t) < 1e-6:
                continue
            t /= np.hypot(*t)
            p = linea.interpolate(s)
            x, y = p.x - t[1] * offs, p.y + t[0] * offs
            f = fraccion_asfalto(self._pix(x, y), self.endm)
            w = ancho_integral_menos_fondo(offs, f)
            if w is not None:
                ws.append(w)
                f_eje.append(float(np.nanmean(f[np.abs(offs) <= 2])))
        if not ws:
            return None
        return {"ancho_total_m": float(np.median(ws)), "frac_eje": float(np.median(f_eje)), "n_est": len(ws)}


def ddv_tramo(linea: LineString, arbol_ext, exts, paso: float = 10.0, maxd: float = 60.0) -> float | None:
    """Derecho de vía (m) = distancia entre manzanas a ambos lados (mediana de estaciones). exts: bordes de manzana."""
    d = []
    for s in np.arange(paso / 2, linea.length, paso):
        p = linea.interpolate(s)
        a, b = linea.interpolate(max(s - 3, 0)), linea.interpolate(min(s + 3, linea.length))
        t = np.array([b.x - a.x, b.y - a.y])
        if np.hypot(*t) < 1e-6:
            continue
        t /= np.hypot(*t)
        n = np.array([-t[1], t[0]])
        lados = []
        for sg in (1, -1):
            r = LineString([p, Point(p.x + sg * n[0] * maxd, p.y + sg * n[1] * maxd)])
            idx = arbol_ext.query(r, predicate="intersects")
            lados.append(min((r.intersection(exts[i]).distance(p) for i in idx), default=np.nan))
        if np.all(np.isfinite(lados)):
            d.append(sum(lados))
    return float(np.median(d)) if d else None


def _estimar(sentido: str, mly: dict | None, s2: dict | None, ddv: float | None, clase_s2: str | None, origen: str) -> dict:
    """Combina evidencias de UN tramo en {fuente, fecha, ancho_m, ancho_min_m, ancho_max_m, metodo}.
    mly: props Mapillary (ancho_m/ancho_min_m/ancho_max_m/ancho_sentido_a_m/_b_m/fecha_mas_reciente) de 2023+.
    s2: {'ancho_total_m', 'fecha'} del desmezclado. Prioridad: Mapillary completo > S2 > solo cota DdV.
    Sin ancho -> ancho_m None (solo cota). Tramo largo sin indicio de obra nueva/Mapillary: None (queda incierto)."""
    uno = sentido != "ambos"
    cota = ddv
    if mly:
        a, b = mly.get("ancho_sentido_a_m"), mly.get("ancho_sentido_b_m")
        if not uno and mly.get("ancho_m"):
            w, lo, hi = mly["ancho_m"], mly.get("ancho_min_m") or mly["ancho_m"], mly.get("ancho_max_m") or mly["ancho_m"]
            m = "mapillary_completo"
        elif uno and (a or b):
            v = [x for x in (a, b) if x]
            w, lo, hi = float(np.mean(v)), min(v), max(v) if len(v) > 1 else v[0] * 1.3
            m = "mapillary_un_sentido"
        else:
            w = None
        if w:
            hi = max(hi, w)
            if cota:
                hi = min(hi, cota)
                w = min(w, hi)
            lo = min(lo, w)
            return {"fuente": "mapillary", "fecha": mly.get("fecha_mas_reciente"), "ancho_m": round(w, 1),
                    "ancho_min_m": round(lo, 1), "ancho_max_m": round(hi, 1), "metodo": m}
    if origen == "tramo_largo" and clase_s2 != "posible_obra_nueva":
        return {}
    if s2 and s2.get("ancho_total_m") is not None:
        w = s2["ancho_total_m"] / (2 if uno else 1)
        err = MAE_S2_M / (2 if uno else 1)
        lo, hi = min(w, max(ANCHO_MIN_FISICO_M, w - err)), max(w, ANCHO_MIN_FISICO_M) + err
        if cota:
            hi = min(hi, cota)
            w = min(w, hi)
            lo = min(lo, w)
        return {"fuente": "sentinel2_desmezcla", "fecha": s2.get("fecha"), "ancho_m": round(w, 1),
                "ancho_min_m": round(lo, 1), "ancho_max_m": round(hi, 1),
                "metodo": "integral_menos_fondo" + ("_mitad_supone_calzada_simetrica" if uno else "")}
    if cota:
        return {"fuente": "ddv_mgn2020", "fecha": "2020-02", "ancho_m": None, "ancho_min_m": 0.0,
                "ancho_max_m": round(cota, 1), "metodo": "solo_cota_derecho_de_via"}
    return {}


def estimar(sentido, mly, s2, ddv, clase_s2, origen):
    """Marca la evidencia insuficiente sin alterar los anchos diagnósticos."""
    est = _estimar(sentido, mly, s2, ddv, clase_s2, origen)
    if not est:
        return est
    ancho, minimo, maximo = (est[k] for k in ("ancho_m", "ancho_min_m", "ancho_max_m"))
    if maximo < 3 or (ancho is not None and ancho < 2.5):
        est["estado"] = "sin_evidencia_calzada"
    if ancho is not None and ancho > 0 and (maximo - minimo) / ancho > 1.5:
        est["confianza"] = "muy_baja"
    return est


def m2_intervalo(est: dict, largo_m: float) -> dict:
    if est.get("estado") == "sin_evidencia_calzada":
        return dict.fromkeys(("area_m2", "area_min_m2", "area_max_m2"))
    mx = est["ancho_max_m"] * largo_m
    return {"area_m2": round(est["ancho_m"] * largo_m, 1) if est["ancho_m"] is not None else None,
            "area_min_m2": round(est["ancho_min_m"] * largo_m, 1), "area_max_m2": round(mx, 1)}
