"""Reconstrucción contextual de calzada (medición v5). Contrato: docs/CONTEXTO_IA.md.

Determinista, sin IA. Todos los parámetros están en config.py (heurística, calibrar con validación).
Pasos: (1) detectores de evidencia (sombra); (2) modelo de bordes L(s)/R(s) por calzada ajustado solo con
estaciones fiables; (3) clasificación final disjunta: directo / inferido (sombra, vehículo, follaje) /
excluido / incierto.
"""

from __future__ import annotations

import json
import math
import os

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

from . import calzada, config, continuidad, geo, limite_manzana, limite_mds
from .segmentacion import DESCONOCIDO, OTRO, textura_local

# ------------------------------------------------------------------ detector de sombra (raster)


def _interseccion_robusta(a, b):
    """a ∩ b; ante TopologyException (segmentos casi coincidentes) reintenta sobre rejilla de 1 mm."""
    try:
        return a.intersection(b)
    except shapely.errors.GEOSException:
        a, b = shapely.make_valid(a), shapely.make_valid(b)
        try:
            return a.intersection(b)
        except shapely.errors.GEOSException:
            return shapely.intersection(a, b, grid_size=0.001)


def detectar_sombra(
    rgb: np.ndarray, clases: np.ndarray, asfalto: np.ndarray, gsd: float | None = None
) -> np.ndarray:
    """Máscara de sombra: rgb (3,H,W) en 0-1, clases (H,W), asfalto (H,W) bool = asfalto soleado (referencia).

    Luminancia relativa baja respecto del asfalto vecino + cromaticidad conservada + textura compatible.
    Solo en píxeles sin clasificar o 'otro' (el follaje oscuro y el asfalto ya detectado no cuentan).
    Modelo de tonos: referencia global de la escena (mediana de luminancia/cromaticidad del asfalto).
    """
    lum = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
    if asfalto.sum() < config.SEG_MIN_PIXELES_AJUSTE:
        return np.zeros(lum.shape, bool)
    ref_lum = float(np.median(lum[asfalto]))
    suma = np.maximum(rgb.sum(0), 1e-6)
    norm = rgb / suma
    ref_c = np.array([np.median(norm[c][asfalto]) for c in range(3)])
    dist_c = np.abs(norm - ref_c[:, None, None]).max(0)
    # En luminancias muy bajas la cromaticidad es ruido: se acepta.
    croma_ok = (dist_c < config.SOMBRA_CROMA_TOL) | (lum < 0.08)
    textura = textura_local(lum.astype(np.float32), config.px_gsd(config.SEG_VENTANA_TEXTURA_PX, gsd, 3))
    return (
        np.isin(clases, (DESCONOCIDO, OTRO))
        & (lum < config.SOMBRA_REL_MAX * ref_lum)
        & croma_ok
        & (textura < config.SOMBRA_TEXTURA_MAX)
    )


# ------------------------------------------------------------------ modelo de bordes
def _estaciones(linea, paso: float):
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


def _borde_lado(
    w_vis, termina, paso: float, bloquea=None, gsd: float | None = None, motivo=None, ocluido=None
):
    """Borde robusto por lado: (w_uso, estado, con_borde).

    w_uso = mediana móvil (VENTANA_ANCHO_M) de los anchos medidos, SIN recortar al ancho local: salta
    sombras/vehículos usando las estaciones vecinas y no sigue picos cortos (estacionamientos).
    estado 0 fiable (|medido - robusto| <= TOLERANCIA_ANCHO_M y terminador no-asfalto no oscuro),
    1 interpolado, 2 incierto. con_borde: hay estaciones vecinas con asfalto.
    Una racha no fiable solo se interpola (estado 1) con asfalto fiable de la misma calzada a AMBOS lados
    a lo largo del eje, sin cortes de topología/exclusión (`bloquea(w_uso)` -> bool por estación), con
    longitud <= GAP_MAX_M (hasta GAP_MAX_OCLUIDO_M si >= FRACCION_OCLUIDO_MIN de sus estaciones tienen
    sombra/follaje justo tras el asfalto visible, `ocluido`: firma de oclusión) y con anchos de entrada/salida
    compatibles (CTX_SALTO_ANCHO_MAX_M); si no, 2.
    """
    robusto = calzada._mediana_movil(
        np.where(w_vis > 0, w_vis, np.nan), int(round(config.VENTANA_ANCHO_M / paso))
    )
    con_borde = np.isfinite(robusto)
    w_uso = np.where(con_borde, robusto, 0.0)
    fiable = con_borde & (np.abs(w_vis - w_uso) <= config.m_gsd(config.TOLERANCIA_ANCHO_M, gsd)) & termina
    estado = np.where(fiable, 0, 1).astype(np.int8)
    bloq = bloquea(w_uso) if bloquea is not None else np.zeros(len(w_vis), bool)
    n, i = len(w_vis), 0
    while i < n:
        if fiable[i] or not con_borde[i]:
            i += 1
            continue
        j = i
        while j < n and not fiable[j] and con_borde[j]:
            j += 1
        bilateral = i > 0 and j < n and fiable[i - 1] and fiable[j]
        corta = bool(bloq[i:j].any())
        salto = bilateral and abs(w_vis[i - 1] - w_vis[j]) > config.CTX_SALTO_ANCHO_MAX_M
        largo = (j - i) * paso
        tope = config.GAP_MAX_M
        if ocluido is not None and ocluido[i:j].mean() >= config.FRACCION_OCLUIDO_MIN:
            tope = config.GAP_MAX_OCLUIDO_M
        if largo > tope or not bilateral or corta or salto:
            estado[i:j] = 2
            if motivo is not None:  # diagnóstico: primera causa del corte (no cambia resultados)
                motivo[i:j] = (
                    "tramo_largo" if largo > tope
                    else "sin_asfalto_fiable_a_ambos_lados" if not bilateral
                    else "cruce_o_exclusion" if corta else "salto_de_ancho"
                )  # fmt: skip
        i = j
    return w_uso, estado, con_borde


def _firma_sombra(pre, post):
    """Firma física de sombra en la cara exterior de un escalón (medias RGB 0-1 antes/después): más oscura que
    el asfalto interior (SOMBRA_REL_MAX), croma baja y más azul (luz de cielo); no un cambio de material."""
    lp, lq = pre.mean(), post.mean()
    if lq >= config.SOMBRA_REL_MAX * lp:
        return False
    bp, bq = pre[2] / max(pre.sum(), 1e-6), post[2] / max(post.sum(), 1e-6)
    croma = post.max() - post.min()
    return bool(bq - bp > config.SOMBRA_BORDE_AZUL_MIN and croma < config.SOMBRA_BORDE_CROMA_MAX)


def _escalones_lado(pos, nor, signo, w, imagen, gsd, sombra_out=None):
    """Posición (m desde el eje) del primer escalón fuerte de brillo en el perfil transversal, o NaN.

    Brillo medio de VENTANA m antes y después de cada radio candidato (>= BORDE_ESCALON_MIN_M y < w - 0.5);
    escalón = |después - antes| > UMBRAL; se toma el máximo dentro de la ventana del primer cruce.
    Con `imagen` = (gris, tf, rgb) y SOMBRA_BORDE activo: un escalón con firma de sombra en su cara exterior,
    el cual reaparece asfalto (brillo y croma del interior) a <= SOMBRA_BORDE_N_M NO es borde: se sigue al
    siguiente escalón; si no reaparece, el lado queda NaN y se marca `sombra_out[i]` (incierto, no se corta).
    """
    gris, tf = imagen[0], imagen[1]
    rgb = imagen[2] if len(imagen) > 2 and config.SOMBRA_BORDE_ACTIVO else None
    inv = ~tf
    res = np.full(len(pos), np.nan)
    L = max(config.BORDE_ESCALON_VENTANA_M, 2 * (gsd or 0.0))
    paso = max(0.5, (gsd or 0.5) / 2)
    nr = int(round(L / paso))
    for i in range(len(pos)):
        if w[i] < config.BORDE_ESCALON_MIN_M + 1.0:
            continue
        r = np.arange(0.0, w[i] + L + 1e-6, paso)
        xy = pos[i] + signo * nor[i] * r[:, None]
        col, fil = inv * (xy[:, 0], xy[:, 1])
        c, f = np.floor(col).astype(int), np.floor(fil).astype(int)
        ok = (f >= 0) & (f < gris.shape[0]) & (c >= 0) & (c < gris.shape[1])
        if not ok.all():
            continue
        g = gris[f, c].astype(np.float64)
        cs = np.concatenate([[0.0], np.cumsum(g)])
        k = np.arange(nr, len(r) - nr)  # índices candidatos con ventana completa a ambos lados
        k = k[(r[k] >= config.BORDE_ESCALON_MIN_M) & (r[k] <= w[i] - 0.5)]
        if not k.size:
            continue
        salto = (cs[k + nr + 1] - cs[k + 1]) / nr - (cs[k + 1] - cs[k + 1 - nr]) / nr
        fuerte_m = np.abs(salto) > config.BORDE_ESCALON_UMBRAL
        if rgb is None:
            fuerte = np.flatnonzero(fuerte_m)
            if fuerte.size:
                j = fuerte[0]
                fin = j
                while fin + 1 < len(k) and fin - j < nr and fuerte_m[fin + 1]:
                    fin += 1
                jm = j + int(np.argmax(np.abs(salto[j : fin + 1])))
                res[i] = r[k[jm]]
            continue
        cc = np.concatenate([np.zeros((1, 3)), np.cumsum(rgb[:, f, c].T.astype(np.float64), axis=0)])

        def med(a, b, cc=cc):  # media RGB de los índices [a, b)
            return (cc[b] - cc[a]) / (b - a)

        inicio = 0
        while True:
            fuerte = np.flatnonzero(fuerte_m[inicio:]) + inicio
            if not fuerte.size:
                break
            j = fuerte[0]
            fin = j
            while fin + 1 < len(k) and fin - j < nr and fuerte_m[fin + 1]:
                fin += 1
            jm = j + int(np.argmax(np.abs(salto[j : fin + 1])))
            kk = k[jm]
            pre, post = med(kk + 1 - nr, kk + 1), med(kk + 1, kk + 1 + nr)
            if not _firma_sombra(pre, post):
                res[i] = r[kk]
                _diag("corte", pos[i], signo, r[kk], w[i])
                break
            # ¿reaparece asfalto (brillo y cromaticidad del interior) dentro de SOMBRA_BORDE_N_M y de la cota?
            lejos = r[kk] + config.SOMBRA_BORDE_N_M
            fin_m = np.flatnonzero((k > kk) & (r[k] <= lejos) & (salto > config.BORDE_ESCALON_UMBRAL))
            sal = None
            for m in fin_m:
                km = k[m]
                h = max(1, nr // 2)  # el asfalto debe sostenerse en las dos mitades (no un escalón mezclado)
                mitades = (med(km + 1, km + 1 + h), med(km + 1 + h, km + 1 + nr))
                despues = med(km + 1, km + 1 + nr)
                npre = pre / max(pre.sum(), 1e-6)
                nd = despues / max(despues.sum(), 1e-6)
                if (
                    all(abs(x.mean() - pre.mean()) <= config.BORDE_ESCALON_UMBRAL for x in mitades)
                    and np.abs(nd - npre).max() < config.SOMBRA_CROMA_TOL
                ):
                    sal = m
                    break
            _diag("sombra_sin_reaparicion" if sal is None else "sombra_reaparece", pos[i], signo, r[kk], w[i])
            if sal is None:
                if sombra_out is not None:
                    sombra_out[i] = True
                break  # sin evidencia: ni corta ni inventa borde
            inicio = sal + nr + 1  # seguir tras el fin de la sombra
    return res


def _diag(tipo, p, signo, r, w):
    """Diagnóstico opcional (PLATINUS_SOMBRA_DIAG=archivo.jsonl): un evento por estación-lado con escalón."""
    ruta = os.getenv("PLATINUS_SOMBRA_DIAG")
    if ruta:
        with open(ruta, "a", encoding="utf-8") as fh:
            ev = [tipo, float(p[0]), float(p[1]), signo, float(r), float(w)]
            fh.write(json.dumps([ev[0]] + [round(x, 1) for x in ev[1:]]) + "\n")


_SOMBRA_INCIERTA = [0]  # diagnóstico: estaciones-lado con borde incierto por sombra


def _aplicar_escalon(pos, nor, w_vis, termina, imagen, gsd, paso_real, continuo: bool):
    """Recorta w_vis (in situ) al escalón de imagen; con `continuo` exige coherencia a lo largo del eje."""
    if imagen is None:
        return
    nv = max(1, int(round(config.BORDE_CONT_M / paso_real)))
    for k, signo in enumerate((1.0, -1.0)):
        inc = np.zeros(len(pos), bool)
        esc = _escalones_lado(pos, nor, signo, w_vis[k], imagen, gsd, inc)
        if inc.any():  # sombra sin evidencia de borde: no se corta ni se cierra el borde (queda incierto)
            termina[k][inc] = False
            _SOMBRA_INCIERTA[0] += int(inc.sum())
        if continuo:
            med = np.full(len(esc), np.nan)
            for i in range(len(esc)):
                v = esc[max(0, i - nv) : i + nv + 1]
                v = v[np.isfinite(v)]
                if v.size < config.BORDE_CONT_FRAC * min(len(esc), 2 * nv + 1):
                    continue
                m = np.median(v)
                if np.mean(np.abs(v - m) <= config.BORDE_CONT_TOL_M) >= 0.7:
                    med[i] = m
            esc = med
        cortar = np.isfinite(esc) & (esc < w_vis[k] - config.m_gsd(config.BORDE_ESCALON_MARGEN_M, gsd))
        w_vis[k][cortar] = esc[cortar]
        termina[k][cortar] = True


def _perfiles(pos, nor, signo, r, imagen):
    """Brillo (gris) y r-b a lo largo de cada perfil transversal: (n, len(r)); NaN fuera de imagen."""
    gris, tf, rgb = imagen[0], imagen[1], imagen[2]
    xy = pos[:, None, :] + signo * nor[:, None, :] * r[None, :, None]
    col, fil = (~tf) * (xy[..., 0], xy[..., 1])
    c, f = np.floor(col).astype(int), np.floor(fil).astype(int)
    ok = (f >= 0) & (f < gris.shape[0]) & (c >= 0) & (c < gris.shape[1])
    fc, cc = f.clip(0, gris.shape[0] - 1), c.clip(0, gris.shape[1] - 1)
    v = np.where(ok, gris[fc, cc], np.nan).astype(np.float64)
    rb = np.where(ok, rgb[0][fc, cc].astype(np.float64) - rgb[2][fc, cc], np.nan)
    return v, rb


def _bordes_ref_axial(pos, nor, w_vis, imagen, gsd, paso_real):
    """Radio (m) del primer cambio de material respecto a la referencia axial local, por lado: (2, n) con NaN.

    Referencia = mediana del brillo y de r-b en la banda axial |r| <= REF_AXIAL_BANDA_M (calzada segura) sobre
    ±REF_AXIAL_VENTANA_M a lo largo del eje; sigma = MAD robusta de la misma banda (piso REF_AXIAL_SIGMA_MIN).
    Borde = primer r >= BORDE_ESCALON_MIN_M (centro de la ventana) cuya media sobre REF_AXIAL_SOSTEN_M supera
    la referencia en REF_AXIAL_K sigmas (más claro o más rojizo: suelo, concreto, cochera; sombras/vehículos
    oscuros no cuentan). Atrapa la transición gradual calzada→frontal que el escalón local no ve.
    """
    paso = max(0.5, (gsd or 0.5) / 2)
    cota = float(np.max(w_vis)) if np.size(w_vis) else 0.0
    n = len(pos)
    out = np.full((2, n), np.nan)
    if n == 0 or cota <= config.BORDE_ESCALON_MIN_M:
        return out
    r = np.arange(0.0, cota + config.REF_AXIAL_SOSTEN_M + 1e-6, paso)
    pf = [_perfiles(pos, nor, s, r, imagen) for s in (1.0, -1.0)]
    banda = r <= config.REF_AXIAL_BANDA_M
    h = max(1, int(round(config.REF_AXIAL_VENTANA_M / paso_real)))
    ns = max(1, int(round(config.REF_AXIAL_SOSTEN_M / paso)))
    for q in (0, 1):  # 0: brillo, 1: r-b
        eje = np.concatenate([pf[0][q][:, banda], pf[1][q][:, banda]], axis=1)
        ref = np.full(n, np.nan)
        sig = np.full(n, np.nan)
        for i in range(n):
            x = eje[max(0, i - h) : i + h + 1].ravel()
            x = x[np.isfinite(x)]
            if x.size < 8:
                continue
            ref[i] = np.median(x)
            sig[i] = max(config.REF_AXIAL_SIGMA_MIN, 1.4826 * np.median(np.abs(x - ref[i])))
        for k in (0, 1):
            p = pf[k][q]
            cs = np.concatenate([np.zeros((n, 1)), np.cumsum(np.nan_to_num(p, nan=0.0), axis=1)], axis=1)
            ok = np.concatenate([np.zeros((n, 1)), np.cumsum(np.isfinite(p), axis=1)], axis=1)
            m = len(r) - ns + 1
            media = (cs[:, ns : ns + m] - cs[:, :m]) / ns
            completo = (ok[:, ns : ns + m] - ok[:, :m]) == ns
            rr = r[:m] + ns * paso / 2  # un escalón queda en el centro de la ventana que lo detecta
            desvio = completo & (media > (ref + config.REF_AXIAL_K * sig)[:, None]) & (
                rr[None, :] >= config.BORDE_ESCALON_MIN_M
            )
            hay = desvio.any(axis=1)
            borde = np.where(hay, rr[np.argmax(desvio, axis=1)], np.nan)
            out[k] = np.where(np.isnan(out[k]), borde, np.fmin(out[k], borde))
    return out


def _aplicar_ref_axial(pos, nor, w_vis, termina, imagen, gsd, paso_real):
    """v11x: recorta w_vis (in situ) al primer cambio de material respecto a la referencia axial."""
    if imagen is None or len(imagen) < 3:
        return
    esc = _bordes_ref_axial(pos, nor, w_vis, imagen, gsd, paso_real)
    for k in (0, 1):
        cortar = np.isfinite(esc[k]) & (esc[k] < w_vis[k] - config.m_gsd(config.BORDE_ESCALON_MARGEN_M, gsd))
        w_vis[k][cortar] = esc[k][cortar]
        termina[k][cortar] = True


def _modelo_via(linea, cota: float, asfalto_local, oscuro, dominio, gsd: float | None = None, imagen=None):
    """Estaciones + anchos visibles + terminadores de una vía."""
    paso = config.PASO_TRANSECTO_M
    pos, t, nor, paso_real = _estaciones(linea, paso)
    n = len(pos)
    w_vis = np.zeros((2, n))
    termina = np.zeros((2, n), bool)
    for k, signo in enumerate((1.0, -1.0)):
        fin = pos + signo * nor * cota
        cortes = shapely.intersection(shapely.linestrings(np.stack([pos, fin], axis=1)), asfalto_local)
        for i in range(n):
            tr = calzada._tramos_radiales(cortes[i], pos[i, 0], pos[i, 1])
            w_vis[k, i] = min(calzada._longitud_contigua(tr, config.m_gsd(config.HUECO_MAX_M, gsd)), cota)
        sonda = pos + signo * nor * (w_vis[k] + config.m_gsd(config.SONDA_BORDE_M, gsd))[:, None]
        ok = ~shapely.contains_xy(oscuro, sonda[:, 0], sonda[:, 1])
        if dominio is not None:
            ok &= shapely.contains_xy(dominio, sonda[:, 0], sonda[:, 1])
        termina[k] = ok & (w_vis[k] > 0) & (w_vis[k] < cota - 0.1)
    modo = config.BORDE_MODO.split("+")
    if imagen is not None and ("escalon" in modo or "escalon_cont" in modo):
        _aplicar_escalon(pos, nor, w_vis, termina, imagen, gsd, paso_real, "escalon_cont" in modo)
    if imagen is not None and config.REF_AXIAL_ACTIVA:
        _aplicar_ref_axial(pos, nor, w_vis, termina, imagen, gsd, paso_real)
    return pos, t, nor, paso_real, w_vis, termina


def _tiras_visibles(pos, t, nor, paso_real, w_vis, termina):
    """Unión de las tiras transversales (±ancho visible) de una vía, para saber qué asfalto ya cubre."""
    hp = paso_real / 2
    a, b = w_vis[0][:, None], w_vis[1][:, None]
    ok = (w_vis[0] + w_vis[1]) > 0
    quad = np.stack([pos + nor * a - t * hp, pos + nor * a + t * hp,
                     pos - nor * b + t * hp, pos - nor * b - t * hp], axis=1)[ok]  # fmt: skip
    if not len(quad):
        return Polygon()
    pol = shapely.make_valid(shapely.polygons(quad))
    return unary_union(pol).buffer(0.05)


MOTIVOS_GEOM = ("otra_calzada", "cruce_cercano", "sonda_fuera_dominio")  # geometría/topología, no algoritmo


class _Motivos:
    """Motivo de la tira (geom, motivo) con mayor solape con un polígono; solo diagnóstico."""

    def __init__(self, mots):
        self.mots = mots
        self.geoms = np.array([g for g, _ in mots], dtype=object)
        self.arbol = shapely.STRtree(self.geoms) if mots else None

    def de(self, p) -> str:
        if self.arbol is None:
            return "n/d"
        i = self.arbol.query(p, predicate="intersects")
        if not len(i):
            return "n/d"
        return self.mots[int(i[int(np.argmax(shapely.area(shapely.intersection(self.geoms[i], p))))])][1]


def _extender_cota(
    linea,
    cota,
    asfalto,
    oscuro,
    dominio,
    envolvente,
    pos,
    nor,
    w_vis,
    termina,
    sat,
    topologia,
    gsd=None,
    motivos=None,
):
    """Cota adaptativa: en lados saturados (`sat`, se actualiza in situ) retraza hasta CTX_COTA_MAX_M.

    Si hay terminador claro antes de la cota extendida, con asfalto continuo (sin huecos > HUECO_MAX_M), sin
    invadir otra calzada objetivo ni cruces y con ancho <= p90 de los anchos fiables vecinos de la misma vía
    + TOLERANCIA_ANCHO_M, el ancho extendido pasa a w_vis/termina y el lado deja de estar saturado.
    """
    ext = min(config.CTX_COTA_MAX_M, 2 * cota)
    if motivos is not None:  # diagnóstico: por qué un lado queda saturado (no cambia resultados)
        motivos[:] = [np.full(len(pos), "sin_margen_cota", object) for _ in (0, 1)]
    if ext <= cota + 1.0 or not any(s.any() for s in sat):
        return
    local = asfalto.intersection(linea.buffer(ext + 1.0 + config.m_gsd(config.SONDA_BORDE_M, gsd)))
    if local.is_empty:
        return
    nuevo = np.zeros((2, len(pos)))
    for k, signo in enumerate((1.0, -1.0)):
        idx = np.flatnonzero(sat[k])
        if idx.size == 0:
            continue
        fin = pos[idx] + signo * nor[idx] * ext
        cortes = shapely.intersection(shapely.linestrings(np.stack([pos[idx], fin], axis=1)), local)
        for m, i in enumerate(idx):
            tr = calzada._tramos_radiales(cortes[m], pos[i, 0], pos[i, 1])
            nuevo[k, i] = min(calzada._longitud_contigua(tr, config.m_gsd(config.HUECO_MAX_M, gsd)), ext)
        w = nuevo[k, idx]
        sonda = pos[idx] + signo * nor[idx] * (w + config.m_gsd(config.SONDA_BORDE_M, gsd))[:, None]
        ok = ~shapely.contains_xy(oscuro, sonda[:, 0], sonda[:, 1])
        mot = np.where(ok, "supera_techo_via", "sonda_oscura").astype(object)
        if dominio is not None:
            fuera = ~shapely.contains_xy(dominio, sonda[:, 0], sonda[:, 1])
            mot[fuera & ok] = "sonda_fuera_dominio"
            ok &= ~fuera
        mot[(w >= ext - 0.1)] = "asfalto_mas_alla_de_ext"
        mot[(w <= cota)] = "sin_extension"
        ok &= (w > cota) & (w < ext - 0.1)
        # no invadir otra calzada objetivo más allá de la cota ni cruces (a ext)
        for j, i in enumerate(idx):
            if not ok[j]:
                continue
            seg = LineString([pos[i] + signo * nor[i] * (cota + 0.2), pos[i] + signo * nor[i] * w[j]])
            if (
                envolvente is not None
                and shapely.intersects(seg, envolvente)
                and seg.intersection(envolvente).length > 0.1
            ):
                ok[j] = False
                mot[j] = "otra_calzada"
            elif any(np.hypot(pos[i, 0] - pt.x, pos[i, 1] - pt.y) <= ext for pt in topologia or ()):
                ok[j] = False
                mot[j] = "cruce_cercano"
        nuevo[k, idx] = np.where(ok, w, 0.0)
        if motivos is not None:
            motivos[k][idx] = mot
    # techo: p90 de anchos fiables vecinos (estaciones no saturadas con terminador) + tolerancia
    ref = np.concatenate([w_vis[k][~sat[k] & termina[k] & (w_vis[k] > 0)] for k in (0, 1)])
    tol = config.m_gsd(config.TOLERANCIA_ANCHO_M, gsd)
    techo = float(np.percentile(ref, 90)) + tol if ref.size else np.inf
    sat0 = [x.copy() for x in sat]
    for k in (0, 1):
        ok = (nuevo[k] > 0) & (nuevo[k] <= max(techo, cota))
        w_vis[k][ok] = nuevo[k][ok]
        termina[k][ok] = True
        sat[k][ok] = False
        # asfalto contiguo (un lado) que supera el techo de la vía (estacionamiento/plaza): se acota al techo
        # y el resto queda fuera (pavimento contiguo), no incierto
        rech = sat[k] & ~sat0[1 - k] & np.isfinite(techo)  # unilateral: un cruce satura ambos lados
        if "sat_incierto" in config.BORDE_MODO.split("+"):
            rech[:] = False  # el lado saturado sigue siendo incierto (no se acota a un techo supuesto)
        w_vis[k][rech] = min(techo, cota)
        termina[k][rech] = True
        sat[k][rech] = False


def _bloqueo_estaciones(linea, pos, paso_real, topologia, nopav, signo, nor):
    """Función (w_uso -> bool por estación) que marca cortes de interpolación de un lado.

    Corta en nodos de intersección/enlace/cambio de carriles (`topologia`, puntos UTM cerca del eje) y
    donde el transecto interpolado (acortado CTX_MARGEN_EXCLUSION_M) cruza una exclusión (isla/camellón).
    """
    n = len(pos)
    topo = np.zeros(n, bool)
    d = (np.arange(n) + 0.5) * paso_real
    for pt in topologia or ():
        if linea.distance(pt) <= config.CTX_TOPO_DIST_M:
            topo |= np.abs(d - linea.project(pt)) <= paso_real + config.CTX_TOPO_DIST_M

    def bloquea(w_uso):
        out = topo.copy()
        if nopav is not None and not nopav.is_empty:
            largo = np.maximum(0.0, w_uso - config.CTX_MARGEN_EXCLUSION_M)
            seg = shapely.linestrings(np.stack([pos, pos + signo * nor * largo[:, None]], axis=1))
            out |= shapely.intersects(seg, nopav) & (w_uso > 0)
        return out

    return bloquea


# ------------------------------------------------------------------ vehículos
def _es_vehiculo(pieza, ejes, entorno) -> bool:
    if not (2.0 <= pieza.area <= 60.0):
        return False
    mrr = pieza.minimum_rotated_rectangle
    if mrr.is_empty or mrr.geom_type != "Polygon" or pieza.area / mrr.area < config.VEH_SOLIDEZ_MIN:
        return False
    c = np.asarray(mrr.exterior.coords)
    e1, e2 = c[1] - c[0], c[2] - c[1]
    largo_v, ancho_v = (e1, e2) if np.hypot(*e1) >= np.hypot(*e2) else (e2, e1)
    largo, ancho = float(np.hypot(*largo_v)), float(np.hypot(*ancho_v))
    if not (
        config.VEH_LARGO_M[0] <= largo <= config.VEH_LARGO_M[1]
        and config.VEH_ANCHO_M[0] <= ancho <= config.VEH_ANCHO_M[1]
    ):
        return False
    cen = pieza.centroid
    linea = min(ejes, key=lambda ln: ln.distance(cen))
    s = linea.project(cen)
    p0, p1 = linea.interpolate(max(0.0, s - 1.0)), linea.interpolate(min(linea.length, s + 1.0))
    eje = np.array([p1.x - p0.x, p1.y - p0.y])
    cosang = abs(float(largo_v @ eje)) / max(largo * float(np.hypot(*eje)), 1e-9)
    if math.degrees(math.acos(min(1.0, cosang))) > config.VEH_ANGULO_MAX_GRADOS:
        return False
    anillo = pieza.buffer(0.6).difference(pieza)
    return anillo.area > 0 and anillo.intersection(entorno).area / anillo.area >= config.VEH_ENTORNO_MIN


def _partes(g):
    return [p for p in shapely.get_parts(g) if isinstance(p, Polygon) and not p.is_empty]


def _poligonos(g):
    if g is None or g.is_empty:
        return Polygon()
    return geo.solo_poligonos(shapely.make_valid(g))


# ------------------------------------------------------------------ reconstrucción
def reconstruir(asfalto, vias, gsd: float, ev: dict) -> dict:
    """Clasificación disjunta de la calzada.

    asfalto: asfalto visible (UTM). vias: [(id, LineString, cota_m)]. ev: geometrías de evidencia
    {"sombra", "follaje", "nopavimento" (concreto/banqueta/camellón), "otro", "dominio"} (None = vacío).
    Devuelve geometrías `directo, inferido_{sombra,vehiculo,follaje}, excluido, incierto`, `bordes`, `anchos`.
    """
    vacio = Polygon()
    g = lambda k: ev.get(k) if ev.get(k) is not None else vacio  # noqa: E731
    sombra, follaje, nopav = g("sombra"), g("follaje"), g("nopavimento")
    res = {
        k: vacio
        for k in (
            "directo",
            "inferido_sombra",
            "inferido_vehiculo",
            "inferido_follaje",
            "excluido",
            "incierto",
        )
    }
    res |= {"bordes": [], "anchos": [], "calzada": vacio}
    if asfalto is None or asfalto.is_empty:
        return res
    oscuro = unary_union([sombra, g("desconocido")])
    oclusor = unary_union([oscuro, follaje])  # firma de oclusión (sombra/árbol) para tramos largos
    shapely.prepare(oclusor)
    dominio_ev = ev.get("dominio")
    shapely.prepare(oscuro)
    if dominio_ev is not None:
        shapely.prepare(dominio_ev)
    tiras, tiras_inc, tiras_sat, zonas_via = [], [], [], {}
    mot_sat: list = []  # (tira saturada, motivo) solo diagnóstico
    mot_inc: list = []  # (tira de borde incierto, motivo del corte) solo diagnóstico
    topologia = ev.get("topologia")
    # Asfalto que otra calzada objetivo ya mide (tiras con ancho visible <= cota), no el buffer de su eje:
    # un buffer OSM sin asfalto medido debajo no explica el asfalto contiguo a la cota.
    modelos, cubierto = {}, []
    for n_via, (_, linea, cota) in enumerate(vias):
        if linea is None or linea.length <= 0:
            continue
        # la sonda de saturación está a cota + sonda (>= 1.5 px): `local` debe llegar más allá
        local = asfalto.intersection(linea.buffer(cota + 1.0 + config.m_gsd(config.SONDA_BORDE_M, gsd)))
        if local.is_empty:
            continue
        modelos[n_via] = (local, _modelo_via(linea, cota, local, oscuro, dominio_ev, gsd, ev.get("imagen")))
        cubierto.append(_tiras_visibles(*modelos[n_via][1]))
    envolvente = unary_union(cubierto) if cubierto else vacio
    shapely.prepare(envolvente)
    for n_via, (via_id, linea, cota) in enumerate(vias):
        if n_via not in modelos:
            continue
        local, (pos, t, nor, paso_real, w_vis, termina) = modelos[n_via]
        # en un cruce la calle transversal continúa más allá de la cota: no es saturación
        lejos = np.ones(len(pos), bool)
        for pt in topologia or ():
            lejos &= np.hypot(pos[:, 0] - pt.x, pos[:, 1] - pt.y) > cota
        sat = []
        for k, sg in enumerate((1.0, -1.0)):
            sonda_m = config.m_gsd(config.SONDA_BORDE_M, gsd)
            px, py = (pos + sg * nor * (cota + sonda_m)).T
            sat.append(
                lejos
                & (w_vis[k] >= cota - 0.1)
                & shapely.contains_xy(local, px, py)
                & ~shapely.contains_xy(envolvente, px, py)  # otra calzada objetivo ya cubre ese asfalto
            )
        motivos_sat: list = []
        _extender_cota(
            linea,
            cota,
            asfalto,
            oscuro,
            dominio_ev,
            envolvente,
            pos,
            nor,
            w_vis,
            termina,
            sat,
            topologia,
            gsd,
            motivos_sat,
        )
        uso, estado, valido, mot_borde = {}, {}, {}, {}
        for k in (0, 1):
            bloquea = _bloqueo_estaciones(linea, pos, paso_real, topologia, nopav, (1.0, -1.0)[k], nor)
            mot_borde[k] = np.full(len(pos), "", object)
            sonda = pos + (1.0, -1.0)[k] * nor * (w_vis[k] + config.m_gsd(config.SONDA_BORDE_M, gsd))[:, None]
            ocl = shapely.contains_xy(oclusor, sonda[:, 0], sonda[:, 1])
            uso[k], estado[k], valido[k] = _borde_lado(
                w_vis[k], termina[k], paso_real, bloquea, gsd, mot_borde[k], ocl
            )
        hp = paso_real / 2
        tiras_via = []
        for i in range(len(pos)):
            if uso[0][i] + uso[1][i] <= 0:
                continue
            pi, ti, ni = pos[i], t[i], nor[i]
            q = Polygon([pi + ni * uso[0][i] - ti * hp, pi + ni * uso[0][i] + ti * hp,
                         pi - ni * uso[1][i] + ti * hp, pi - ni * uso[1][i] - ti * hp])  # fmt: skip
            if not q.is_valid or q.area <= 0:
                continue
            tiras.append(q)
            tiras_via.append(q)
            if estado[0][i] == 2 or estado[1][i] == 2:
                tiras_inc.append(q)
                mot_inc.append((q, mot_borde[0][i] if estado[0][i] == 2 else mot_borde[1][i]))
            # Cota saturada (DECISIONS #25): el asfalto visible llega a la cota OSM -> borde real desconocido
            for k, sg in ((0, 1.0), (1, -1.0)):
                if sat[k][i] and uso[k][i] > 0:
                    m = Polygon([pi - ti * hp, pi + ti * hp, pi + sg * ni * uso[k][i] + ti * hp,
                                 pi + sg * ni * uso[k][i] - ti * hp])  # fmt: skip
                    if m.is_valid and m.area > 0:
                        tiras_sat.append(m)
                        mot_sat.append((m, motivos_sat[k][i] if motivos_sat else "sin_margen_cota"))
        if tiras_via:
            zonas_via[via_id] = unary_union(tiras_via).buffer(0.05)
        for k, signo in ((0, 1.0), (1, -1.0)):
            pts = pos + signo * nor * uso[k][:, None]
            i = 0
            while i < len(pts):
                j = i
                while j < len(pts) and estado[k][j] == estado[k][i] and valido[k][j] == valido[k][i]:
                    j += 1
                if valido[k][i]:
                    seg = pts[max(0, i - 1) : j + 1] if j - i == 1 else pts[i:j]
                    if len(seg) >= 2:
                        res["bordes"].append(
                            (via_id, "izq" if k == 0 else "der", int(estado[k][i]), LineString(seg))
                        )
                i = j
        tot = (uso[0] + uso[1])[(uso[0] + uso[1]) > 0]
        if tot.size:
            res["anchos"].append({
                "via_id": via_id, "mediana_m": float(np.median(tot)), "p10_m": float(np.percentile(tot, 10)),
                "p90_m": float(np.percentile(tot, 90)), "estaciones": int(tot.size),
                "fuente": "medido en imagen (transectos); no es ancho OSM",
            })  # fmt: skip
    if not tiras:
        res["excluido"] = asfalto
        return res
    zona = unary_union(tiras).buffer(0.05)
    res["zonas_via"] = zonas_via
    res["calzada"] = zona  # dentro de los bordes de la referencia (límite de la recuperación multitemporal)
    inc = unary_union(tiras_inc).buffer(0.05) if tiras_inc else vacio
    directo = _poligonos(asfalto.intersection(zona))
    saturado = vacio
    if tiras_sat:
        saturado = _poligonos(directo.intersection(unary_union(tiras_sat).buffer(0.05)))
        directo = _poligonos(directo.difference(saturado))
    excluido = [_poligonos(asfalto.difference(zona))]
    cand = zona.difference(asfalto)
    dominio = ev.get("dominio")
    if dominio is not None:
        cand = _interseccion_robusta(cand, dominio)
    cand = _poligonos(cand.buffer(-config.m_gsd(0.15, gsd, 0.5)).buffer(config.m_gsd(0.15, gsd, 0.5)))
    ajeno = vacio
    otras = ev.get("otras_vias")
    if otras and not saturado.is_empty:
        # Evidencia geométrica: asfalto saturado dentro de la cota propia de OTRA vía OSM (no del corredor)
        # es pavimento de esa vía (transversal/frontal): se excluye de esta, no queda incierto ni medido.
        # La otra vía se mide por su cuenta (sin doble conteo).
        zona_o = unary_union([ln.buffer(w) for ln, w in otras])
        ajeno = _poligonos(saturado.intersection(zona_o))
        saturado = _poligonos(saturado.difference(zona_o))
        excluido.append(ajeno)
    incierto = [saturado] if not saturado.is_empty else []
    causas: list[tuple[str, str, object]] = []  # (causa, detalle, geom): solo diagnóstico
    if not saturado.is_empty:
        tiras_m = np.array([m for m, _ in mot_sat], dtype=object)
        arbol = shapely.STRtree(tiras_m)
        for q in _partes(saturado):  # motivo = el de la tira con mayor solape
            i = arbol.query(q, predicate="intersects")
            mot = "sin_margen_cota"
            if len(i):
                sol = shapely.area(shapely.intersection(tiras_m[i], q))
                mot = mot_sat[int(i[int(np.argmax(sol))])][1]
            cs = "fallo_algoritmo"
            if mot == "sonda_oscura":
                cs = "sombra"
            elif mot in MOTIVOS_GEOM:
                cs = "error_geometrico"
            causas.append((cs, "cota_saturada:" + mot, q))
    motivos_inc = _Motivos(mot_inc)
    # Corte de interpolación: incierto, salvo que una exclusión visible lo explique.
    for p in _partes(_poligonos(cand.intersection(inc))):
        if p.area >= config.INCIERTO_MIN_M2:
            if p.intersection(nopav).area < 0.5 * p.area:
                causas.append(
                    ("fallo_algoritmo", "interrupcion_artificial:" + motivos_inc.de(p), p)
                )
            (excluido if p.intersection(nopav).area >= 0.5 * p.area else incierto).append(p)
    cand = _poligonos(cand.difference(inc))
    # Identidad de calzada: zonas de dos calzadas que se solapan (paralelas, enlaces) son ambiguas.
    ids = list(zonas_via)
    solape = unary_union(
        [zonas_via[a].intersection(zonas_via[b]) for x, a in enumerate(ids) for b in ids[x + 1 :]]
    ) if len(ids) > 1 else vacio  # fmt: skip
    if not solape.is_empty:
        incierto.append(_poligonos(cand.intersection(solape)))
        causas.append(("error_geometrico", "calzadas_solapadas", incierto[-1]))
        cand = _poligonos(cand.difference(solape))
    # Solo se infiere lo que toca asfalto visible de la calzada (way) cuyo eje lo genera.
    directo_via = {
        v: _poligonos(asfalto.intersection(z)).buffer(config.CTX_IDENTIDAD_CONTACTO_M)
        for v, z in zonas_via.items()
    }
    propias = []
    for p in _partes(cand):
        dueñas = [v for v, z in zonas_via.items() if p.intersects(z)]
        if any(p.intersects(directo_via[v]) for v in dueñas):
            propias.append(p)
        elif p.area >= config.INCIERTO_MIN_M2:
            incierto.append(p)
            causas.append(("indeterminada", "sin_contacto_con_asfalto_propio", p))
    cand = _poligonos(unary_union(propias)) if propias else vacio
    s_inf = _poligonos(cand.intersection(sombra))
    cand = _poligonos(cand.difference(sombra))
    f_inf = _poligonos(cand.intersection(follaje))
    cand = _poligonos(cand.difference(follaje))
    ejes = [ln for _, ln, _ in vias if ln is not None]
    entorno = unary_union([directo, sombra])
    veh = [p for p in _partes(cand) if _es_vehiculo(p, ejes, entorno)]
    v_inf = _poligonos(unary_union(veh)) if veh else vacio
    cand = _poligonos(cand.difference(v_inf))
    for p in _partes(cand):
        if p.area < config.INCIERTO_MIN_M2:
            continue
        explicado = p.intersection(nopav).area >= 0.5 * p.area
        (excluido if explicado else incierto).append(p)
        if not explicado:
            causas.append(("indeterminada", "residual_sin_explicar", p))
    res["incierto_causas"] = causas
    res.update(
        directo=directo, inferido_sombra=s_inf, inferido_vehiculo=v_inf, inferido_follaje=f_inf,
        excluido=_poligonos(unary_union(excluido)), incierto=_poligonos(unary_union(incierto)),
    )  # fmt: skip
    if limite_mds.activo():  # v7: el borde no pasa del primer edificio del MDS − 1 m (sin MDS: v6)
        limite_mds.aplicar(res, vias)
    if limite_manzana.activo():  # v9: asfalto dentro de manzana (> 5 m del borde) → excluido
        limite_manzana.aplicar(res, interior=ev.get("interior_manzanas"))
    if config.CONTINUIDAD_ACTIVA:  # v10x: franja incierta corta entre tramos medidos consistentes
        res["continuidad_diag"] = diag = continuidad.Counter()
        registro: list | None = [] if os.getenv("PLATINUS_CONT_DIAG") else None
        manzanas = None  # derecho de vía = espacio entre manzanas MGN (None: sin datos)
        try:
            if not res["calzada"].is_empty:
                manzanas = limite_manzana.interior_manzanas(
                    res["calzada"].buffer(5.0).bounds, margen_m=config.CONT_MANZANA_MARGEN_M
                )
        except Exception:  # noqa: BLE001 - sin geopandas/archivo: la regla sigue sin recorte
            manzanas = None
        continuidad.aplicar(
            res, vias, topologia=topologia, nopav=nopav, otras_vias=ev.get("otras_vias"),
            diag=diag, registro=registro, manzanas=manzanas,
        )
        if os.getenv("PLATINUS_CONT_DIAG"):  # diagnóstico: m² por resultado de la regla (JSON por línea)
            with open(os.environ["PLATINUS_CONT_DIAG"], "a", encoding="utf-8") as f:
                d = {k: round(v, 1) for k, v in diag.items()}
                f.write(json.dumps({"diag": d, "runs": registro}) + "\n")
    return res
