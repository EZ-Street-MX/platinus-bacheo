"""Co-registro automático eje OSM <-> imagen: desplazamiento transversal local del prior por tramo.

Adapta coregistro.py (mapa<->imagen). Fase pura no sirve: prior = banda binaria y a lo largo del eje
la correlación es degenerada. Se busca solo el desplazamiento perpendicular t (|t| <= COREG_EJE_MAX_M) que
maximiza la fracción de pavimento candidato (poco saturado, no verde/sombra, lado oscuro si hay dos grupos)
dentro de la banda. Un tramo se mueve solo si el pico es alto, único y supera al cero; si no, no se mueve.
"""

from __future__ import annotations

import numpy as np
from rasterio.features import rasterize
from rasterio.transform import from_origin
from shapely import affinity
from shapely.geometry import LineString
from shapely.ops import unary_union

from . import config
from .segmentacion import otsu_1d

COREG_EJE_MAX_M = 8.0  # |d| máximo (m)
TRAMO_M = 300.0  # longitud de tramo (200-500 m)
VENTANA_M = 40.0  # semiancho de la ventana de evaluación alrededor del eje
MIN_SCORE = 0.6  # fracción mínima de candidato en la banda desplazada
MIN_GANANCIA = 0.08  # mejora mínima sobre el desplazamiento cero
MIN_UNICIDAD = 0.04  # el pico debe superar en esto a cualquier valor a >= 3 m de él


def mascara_candidata(rgb: np.ndarray, valida: np.ndarray) -> np.ndarray:
    """rgb (3,H,W) float 0-255 -> pavimento candidato por color (sin usar el prior)."""
    a = np.moveaxis(rgb, 0, -1) / 255.0
    v, mn = a.max(-1), a.min(-1)
    s = np.where(v > 0, (v - mn) / np.maximum(v, 1e-6), 0)
    exg = (2 * a[..., 1] - a[..., 0] - a[..., 2]) / np.maximum(a.sum(-1), 1e-6)
    cand = (
        valida
        & (v >= config.SEG_V_SOMBRA)
        & (exg < config.SEG_EXG_VEG_TEXTURA)
        & (s < config.SEG_S_MAX_PAVIMENTO)
    )
    if cand.sum() < 500:
        return np.zeros_like(cand)
    x = v[cand]
    t = otsu_1d(x)
    osc, cla = x[x <= t], x[x > t]
    if (
        len(osc) > 0.05 * len(x)
        and len(cla) > 0.05 * len(x)
        and cla.mean() - osc.mean() > config.SEG_SEPARACION_MIN_V
    ):
        cand &= v <= t
    return cand


def _normal(tramo: LineString) -> tuple[float, float] | None:
    (x0, y0), (x1, y1) = tramo.coords[0][:2], tramo.coords[-1][:2]
    d = float(np.hypot(x1 - x0, y1 - y0))
    return None if d < 1 else (-(y1 - y0) / d, (x1 - x0) / d)


def estimar_tramo(tramo: LineString, prior, rgb, valida, transform, gsd: float) -> dict:
    """Desplazamiento (dx, dy) en m del prior de un tramo; (0, 0) con motivo si no es fiable."""
    nulo = {"dx_m": 0.0, "dy_m": 0.0, "movido": False, "score": 0.0}
    n = _normal(tramo)
    if n is None or prior.is_empty:
        return {**nulo, "motivo": "tramo sin dirección"}
    cand = mascara_candidata(rgb, valida)
    if cand.sum() < 500:
        return {**nulo, "motivo": "sin pavimento candidato"}
    ts = np.arange(-COREG_EJE_MAX_M, COREG_EJE_MAX_M + 1e-9, 0.5)
    h, w = cand.shape
    sc = []
    for t in ts:
        b = (
            rasterize(
                [(affinity.translate(prior, n[0] * t, n[1] * t), 1)], out_shape=(h, w), transform=transform
            )
            > 0
        )
        sc.append(float(cand[b].mean()) if b.any() else 0.0)
    sc = np.array(sc)
    i0, ib = int(np.argmin(abs(ts))), int(sc.argmax())
    lejos = abs(ts - ts[ib]) >= 3
    otro = float(sc[lejos].max()) if lejos.any() else 0.0
    ok = sc[ib] >= MIN_SCORE and sc[ib] - sc[i0] >= MIN_GANANCIA and sc[ib] - otro >= MIN_UNICIDAD
    r = {
        "score": float(sc[ib]),
        "score_cero": float(sc[i0]),
        "t_m": float(ts[ib]),
        "movido": bool(ok and ib != i0),
    }
    if not ok or ib == i0:
        return {**nulo, **r, "score": r["score"], "motivo": "no fiable" if not ok else "cero"}
    return {**r, "dx_m": float(n[0] * ts[ib]), "dy_m": float(n[1] * ts[ib]), "motivo": "ok"}


def _tramos(linea: LineString, largo: float = TRAMO_M) -> list[LineString]:
    from shapely.ops import substring

    k = max(1, int(round(linea.length / largo)))
    return [substring(linea, linea.length * i / k, linea.length * (i + 1) / k) for i in range(k)]


def alinear_prior(lineas: list[LineString], prior, ruta_imagen, gsd: float | None = None, leer=None):
    """Prior desplazado por tramo (partición plana alrededor de cada tramo de eje) + info por tramo.

    Nunca lanza: ante cualquier fallo de lectura devuelve el prior original.
    """
    from . import raster

    leer = leer or raster.leer_grilla_utm
    info, partes = [], []
    try:
        for ln in lineas:
            if ln is None or ln.is_empty or ln.length < 20:
                continue
            for tr in _tramos(ln):
                region = tr.buffer(VENTANA_M, cap_style="flat")
                parte = prior.intersection(region)
                if parte.is_empty:
                    continue
                w0, s0, e0, n0 = region.bounds
                g = gsd or 1.0
                ancho, alto = (
                    int(np.ceil((e0 - w0 + 2 * COREG_EJE_MAX_M) / g)),
                    int(np.ceil((n0 - s0 + 2 * COREG_EJE_MAX_M) / g)),
                )
                transform = from_origin(w0 - COREG_EJE_MAX_M, n0 + COREG_EJE_MAX_M, g, g)
                rgb, cob = leer(ruta_imagen, transform, ancho, alto)
                valida = cob & (rgb.sum(0) > 0)
                r = estimar_tramo(tr, parte, rgb, valida, transform, g)
                info.append({"longitud_m": float(tr.length), **r})
                partes.append(affinity.translate(parte, r["dx_m"], r["dy_m"]) if r["movido"] else parte)
    except Exception as e:  # noqa: BLE001 - el co-registro es opcional: sin él, no se mueve
        return prior, [{"movido": False, "motivo": f"error: {e}"}]
    if not partes or not any(i["movido"] for i in info):
        return prior, info
    resto = prior.difference(
        unary_union(
            [
                p
                for p in (
                    prior.intersection(ln.buffer(VENTANA_M, cap_style="flat"))
                    for ln in lineas
                    if ln is not None and not ln.is_empty
                )
            ]
        )
    )
    return unary_union([*partes, resto]), info
