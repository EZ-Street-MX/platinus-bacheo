"""Co-registro automático eje OSM <-> imagen: desplazamiento transversal local del prior por tramo.

Adapta coregistro.py (mapa<->imagen). Fase pura no sirve: prior = banda binaria y a lo largo del eje
la correlación es degenerada. Se busca solo el desplazamiento perpendicular t (|t| <= COREG_EJE_MAX_M) que
maximiza la fracción de pavimento candidato (poco saturado, no verde/sombra, lado oscuro si hay dos grupos)
dentro de la banda. Un tramo se mueve solo si el pico es alto, único y supera al cero; si no, no se mueve.
"""

from __future__ import annotations

import numpy as np
import shapely
from rasterio.transform import from_origin
from shapely import affinity
from shapely.geometry import LineString
from shapely.ops import unary_union

from . import config
from .segmentacion import otsu_1d

COREG_EJE_MAX_M = 15.0  # |d| máximo (m)
TRAMO_M = 150.0  # longitud de tramo
VENTANA_M = 40.0  # semiancho de la región de prior que se desplaza con el tramo
HW_MIN_M, HW_MAX_M = 2.5, 12.0  # semiancho de la banda-plantilla (del prior)
MIN_CONTRASTE = (
    12.0  # niveles 0-255 entre grupo claro y oscuro del perfil; menos = la vía no se ve -> sin evidencia
)
EXG_VEG = 0.08  # ExG sobre el cual el píxel es vegetación (el asfalto INEGI tiene tinte verdoso: ~0.03)
SAT_PESO = 4.0  # peso del croma (max-min, 0-255) respecto a la luminancia en el perfil
COB_MIN = 0.8  # cobertura mínima de la banda con pavimento candidato para aceptar una posición
TOL_COB = 0.03  # posiciones equivalentes al máximo
GAN_COB = 0.15  # mejora mínima de cobertura sobre el desplazamiento cero para moverlo
SALTO_MAX_M = 6.0  # continuidad: salto máximo respecto a los tramos vecinos
RESPALDO_M = 8.0  # |t| desde el cual se exige un vecino movido en el mismo sentido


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


def _perfil(tramo: LineString, n, rgb, valida, transform, extra_m: float, paso_m: float = 2.0):
    """Perfil transversal de oscuridad + croma (mediana a lo largo del tramo), s = -extra..extra a 1 m.
    NaN sin dato.

    Vegetación (ExG alto) cuenta como clara: un árbol sobre el eje no es pavimento. La mediana ignora
    vehículos y marcas viales. Devuelve (s, perfil).
    """
    from scipy.ndimage import map_coordinates

    a = np.moveaxis(rgb, 0, -1).astype(np.float32)
    croma = a.max(-1) - a.min(-1)  # niveles 0-255
    lum = a.mean(-1) + SAT_PESO * croma  # asfalto = oscuro Y poco cromático (suelo y techos: más cromáticos)
    exg = (2 * a[..., 1] - a[..., 0] - a[..., 2]) / np.maximum(a.sum(-1), 1e-6)
    lum = np.where(exg > EXG_VEG, 255.0 * (1 + SAT_PESO / 2), lum)
    lum = np.where(valida, lum, -1.0)
    s = np.arange(-extra_m, extra_m + 1e-9, 1.0)
    d = np.arange(0, tramo.length + 1e-9, paso_m)
    pts = np.array([tramo.interpolate(x).coords[0][:2] for x in d])
    xx = pts[:, 0][:, None] + n[0] * s[None, :]
    yy = pts[:, 1][:, None] + n[1] * s[None, :]
    c = (xx - transform.c) / transform.a
    r = (yy - transform.f) / transform.e
    v = map_coordinates(lum, [r.ravel() - 0.5, c.ravel() - 0.5], order=0, mode="constant", cval=-1.0)
    v = v.reshape(xx.shape)
    v[v < 0] = np.nan
    with np.errstate(all="ignore"):
        ok = np.isfinite(v).mean(0) >= 0.5
        prof = np.where(ok, np.nanmedian(np.where(np.isfinite(v), v, np.nan), 0), np.nan)
    return s, prof


def _oscuro(prof: np.ndarray) -> tuple[np.ndarray, float] | None:
    """Pavimento candidato del perfil: bajo el umbral de Otsu si hay dos grupos separados (>= MIN_CONTRASTE
    niveles y >= 10 % cada uno); si no, la vía no se distingue de su
    entorno (None). Devuelve (máscara, separación)."""
    ok = np.isfinite(prof)
    if ok.sum() < 10:
        return None
    esc = 255.0 * (1 + SAT_PESO / 2)
    t = otsu_1d(prof[ok] / esc) * esc
    osc, cla = prof[ok][prof[ok] <= t], prof[ok][prof[ok] > t]
    if len(osc) < 0.1 * ok.sum() or len(cla) < 0.1 * ok.sum() or cla.mean() - osc.mean() < MIN_CONTRASTE:
        return None
    return ok & (prof <= t), float(cla.mean() - osc.mean())


def _cobertura(osc: np.ndarray, s: np.ndarray, hw: float, ts) -> np.ndarray:
    """cob(t): fracción de la banda (ancho 2*hw) centrada en t que es pavimento candidato; si el pavimento
    visible es más angosto que la banda, se normaliza por ese ancho (no se castiga una vía angosta)."""
    norm = max(1.0, min(2 * hw, float(osc.sum())))
    return np.array([min(1.0, osc[np.abs(s - t) <= hw].sum() / norm) for t in ts])


def _ancho_corrida(osc: np.ndarray, s: np.ndarray, t: float) -> float:
    """Ancho (m) de la corrida contigua de pavimento candidato que contiene (o es más cercana a) s = t."""
    idx = np.flatnonzero(osc)
    if len(idx) == 0:
        return 0.0
    k = int(idx[np.argmin(abs(s[idx] - t))])
    a = b = k
    while a > 0 and osc[a - 1]:
        a -= 1
    while b < len(osc) - 1 and osc[b + 1]:
        b += 1
    return float(s[b] - s[a] + 1)


def estimar_tramo(tramo: LineString, prior, rgb, valida, transform, gsd: float) -> dict:
    """Desplazamiento (dx, dy) en m del prior de un tramo; (0, 0) con motivo si no es fiable.

    Perfil transversal de oscuridad + croma (mediana a lo largo del tramo) -> pavimento candidato (grupo
    oscuro y poco cromático) -> se busca el desplazamiento t (|t| <= COREG_EJE_MAX_M) que cubre la banda del
    prior con pavimento. Si el prior ya cae en el pavimento no se mueve;
    entre posiciones equivalentes se elige
    el centro de la meseta. Sin dos grupos separados (sin evidencia), pico ambiguo (varias mesetas) o pico en
    el borde de la búsqueda, no se mueve y el motivo queda en el resultado.
    """
    nulo = {"dx_m": 0.0, "dy_m": 0.0, "movido": False, "score": 0.0, "evidencia": False}
    n = _normal(tramo)
    if n is None or prior.is_empty:
        return {**nulo, "motivo": "tramo sin dirección"}
    hw = float(np.clip(prior.area / max(tramo.length, 1.0) / 2, HW_MIN_M, HW_MAX_M))
    s, prof = _perfil(tramo, n, rgb, valida, transform, COREG_EJE_MAX_M + hw + 5.5)
    od = _oscuro(prof)
    if od is None:
        return {**nulo, "hw_m": hw, "motivo": "sin contraste"}
    osc, sep = od
    ts = np.arange(-COREG_EJE_MAX_M, COREG_EJE_MAX_M + 1e-9, 1.0)
    c = _cobertura(osc, s, hw, ts)
    i0, cmax = int(np.argmin(abs(ts))), float(c.max())
    r = {"score": cmax, "score_cero": float(c[i0]), "separacion": sep, "hw_m": hw}
    if cmax < COB_MIN:
        return {**nulo, **r, "motivo": "sin contraste"}
    eq = np.flatnonzero(c >= cmax - TOL_COB)
    if np.any(np.diff(eq) > 1):
        return {**nulo, **r, "motivo": "ambiguo"}
    r["evidencia"] = True
    r["ancho_m"] = _ancho_corrida(osc, s, float(ts[int(eq[len(eq) // 2])]))
    if c[i0] >= COB_MIN and cmax - c[i0] < GAN_COB:
        return {**nulo, **r, "t_m": 0.0, "motivo": "cero"}
    it = int(eq[len(eq) // 2])  # centro de la meseta de posiciones equivalentes
    if abs(ts[it]) >= COREG_EJE_MAX_M - 0.5:
        return {**nulo, **r, "evidencia": False, "motivo": "borde de búsqueda"}
    return {
        **r,
        "t_m": float(ts[it]),
        "movido": True,
        "dx_m": float(n[0] * ts[it]),
        "dy_m": float(n[1] * ts[it]),
        "motivo": "ok",
    }


def _consistentes(info_linea: list[dict]) -> None:
    """Continuidad a lo largo del eje. (1) Atípico: difiere > SALTO_MAX_M de sus dos vecinos con evidencia,
    que coinciden entre sí. (2) Sin respaldo: un desplazamiento >= RESPALDO_M (afirmación extraordinaria)
    exige un
    vecino movido en el mismo sentido (|dt| <= SALTO_MAX_M). Ambos casos se anulan: tramo sin mover."""
    t = [i["t_m"] if i.get("movido") else None for i in info_linea]
    for k, i in enumerate(info_linea):
        if not i.get("movido"):
            continue
        vec = [
            info_linea[j]["t_m"]
            for j in (k - 1, k + 1)
            if 0 <= j < len(info_linea) and info_linea[j].get("evidencia")
        ]
        motivo = None
        if (
            len(vec) == 2
            and abs(vec[0] - vec[1]) <= SALTO_MAX_M
            and min(abs(i["t_m"] - v) for v in vec) > SALTO_MAX_M
        ):
            motivo = "atípico"
        elif abs(i["t_m"]) >= RESPALDO_M and not any(
            0 <= j < len(t) and t[j] is not None and abs(t[j] - i["t_m"]) <= SALTO_MAX_M
            for j in (k - 1, k + 1)
        ):
            motivo = "sin respaldo"
        if motivo:
            i.update(movido=False, dx_m=0.0, dy_m=0.0, motivo=motivo)


def _tramos(linea: LineString, largo: float = TRAMO_M) -> list[LineString]:
    from shapely.ops import substring

    k = max(1, int(round(linea.length / largo)))
    return [substring(linea, linea.length * i / k, linea.length * (i + 1) / k) for i in range(k)]


def _poligonos(g):
    """Solo la parte poligonal de g: intersecciones/diferencias pueden dejar líneas o puntos sueltos
    (GeometryCollection) y la unión final falla con 'mixed-dimension'."""
    if g.geom_type in ("Polygon", "MultiPolygon"):
        return g
    return unary_union([p for p in getattr(g, "geoms", []) if p.geom_type in ("Polygon", "MultiPolygon")])


def _radio_region(tr: LineString, otros) -> float:
    """Semiancho de la región de prior de un tramo: VENTANA_M, o la mitad de la distancia mediana a los demás
    ejes (calzadas separadas por camellón: cada sentido se alinea con su propio eje)."""
    if otros is None or otros.is_empty:
        return VENTANA_M
    d = np.median([tr.interpolate(f, normalized=True).distance(otros) for f in (0.1, 0.3, 0.5, 0.7, 0.9)])
    return float(np.clip(d / 2, 6.0, VENTANA_M))


def alinear_prior(lineas: list[LineString], prior, ruta_imagen, gsd: float | None = None, leer=None):
    """Prior desplazado por tramo (partición plana alrededor de cada tramo de eje) + info por tramo.

    Nunca lanza: ante cualquier fallo de lectura devuelve el prior original. Tramos sin evidencia (sin
    contraste,
    ambiguos, atípicos) no se mueven y su motivo queda en info.
    """
    from . import raster

    leer = leer or raster.leer_grilla_utm
    info, partes, regiones = [], [], []
    lineas = [ln for ln in lineas if ln is not None and not ln.is_empty and ln.length >= 20]
    try:
        for k, ln in enumerate(lineas):
            otros = unary_union([o for j, o in enumerate(lineas) if j != k]) if len(lineas) > 1 else None
            fila = []
            for tr in _tramos(ln):
                region = tr.buffer(_radio_region(tr, otros), cap_style="flat")
                parte = _poligonos(prior.intersection(region))
                if parte.is_empty:
                    continue
                w0, s0, e0, n0 = region.bounds
                g = gsd or 1.0
                m = COREG_EJE_MAX_M + 20.0  # margen: desplazamiento + flancos del perfil
                ancho, alto = int(np.ceil((e0 - w0 + 2 * m) / g)), int(np.ceil((n0 - s0 + 2 * m) / g))
                transform = from_origin(w0 - m, n0 + m, g, g)
                rgb, cob = leer(ruta_imagen, transform, ancho, alto)
                valida = cob & (rgb.sum(0) > 0)
                r = estimar_tramo(tr, parte, rgb, valida, transform, g)
                fila.append(({"longitud_m": float(tr.length), "linea": k, **r}, parte, region))
            _consistentes([f[0] for f in fila])
            for i, parte, region in fila:
                info.append(i)
                regiones.append(region)
                partes.append(affinity.translate(parte, i["dx_m"], i["dy_m"]) if i["movido"] else parte)
    except Exception as e:  # noqa: BLE001 - el co-registro es opcional: sin él, no se mueve
        return prior, [{"movido": False, "motivo": f"error: {e}"}]
    if not partes or not any(i["movido"] for i in info):
        return prior, info
    union = unary_union([*partes, _poligonos(prior.difference(unary_union(regiones)))])
    # rejilla de 1 cm: los desplazamientos distintos entre tramos vecinos dejan astillas/huecos degenerados
    return shapely.set_precision(union.buffer(0), 0.01), info
