"""PoC: borde de calzada subpíxel por ajuste de escalón con PSF gaussiana sobre perfiles promediados (INEGI 1 m).

Por vía: estaciones cada PASO_M sobre cada eje OSM (misma geometría que platinus.contexto._estaciones), perfil
transversal de gris 0-1 (media RGB, bilineal, paso 0.25 m, ±R m) por lado. Borde grueso = regla de escalón del
motor (ventana 2 m antes/después, umbral BORDE_ESCALON_UMBRAL, r ≥ 3 m, primer escalón fuerte). Por tramo de N
estaciones con borde grueso coherente: perfil medio (SNR ~ √N) y ajuste LSQ de I(r)=a+(b-a)·Φ((r-e)/s).
σ_b: bootstrap por bloques de estaciones, mitades par/impar (consistencia interna) y simetría de lados (s_L vs s_R).
Sin referencia externa: mide RUIDO de posición del borde, no sesgo (bordillo/sombra/banqueta) ni verdad.
No modifica el motor. Uso: nice python -m scripts.poc.borde_subpixel ["Periférico Sur" ...] [--csv salida.csv]
"""

from __future__ import annotations

import json
import sys
from math import erf, sqrt

import numpy as np
import rasterio
from scipy import ndimage as ndi
from scipy.optimize import least_squares
from scipy.special import ndtr
from shapely.geometry import box

from platinus import ciudad, config, corridor
from platinus.contexto import _estaciones

PASO_M, R_MAX, DR = 4.0, 16.0, 0.25
NTR, NMIN, TOL_M, B = 10, 6, 2.5, 200
OFF = np.arange(0.0, R_MAX + 1e-6, DR)
VENT = 2.0  # igual a config.BORDE_ESCALON_VENTANA_M


def borde_motor(p):
    """Réplica 1D de contexto._escalones_lado (sin sombra): primer escalón fuerte, máximo de su racha. NaN si no hay."""
    nr = int(round(VENT / DR))
    cs = np.concatenate([[0.0], np.cumsum(p)])
    k = np.arange(nr, len(p) - nr)
    k = k[(OFF[k] >= config.BORDE_ESCALON_MIN_M) & (OFF[k] <= R_MAX - VENT)]
    salto = (cs[k + nr + 1] - cs[k + 1]) / nr - (cs[k + 1] - cs[k + 1 - nr]) / nr
    fuerte = np.abs(salto) > config.BORDE_ESCALON_UMBRAL
    if not fuerte.any():
        return np.nan
    j = int(np.flatnonzero(fuerte)[0])
    fin = j
    while fin + 1 < len(k) and fin - j < nr and fuerte[fin + 1]:
        fin += 1
    return float(OFF[k[j + int(np.argmax(np.abs(salto[j : fin + 1])))]])


def modelo(th, r):
    a, b, e, s = th
    return a + (b - a) * ndtr((r - e) / s)


def ajustar(p, e0, s_fija=None, semi=5.0):
    """Ajuste LSQ del escalón en [e0-semi, e0+semi]; devuelve (e, s, contraste, sigma_e_analítico) o None."""
    m = (OFF >= e0 - semi) & (OFF <= e0 + semi) & np.isfinite(p)
    if m.sum() < 14:
        return None
    r, y = OFF[m], p[m]
    a0, b0 = y[: max(2, len(y) // 5)].mean(), y[-max(2, len(y) // 5) :].mean()
    if s_fija is None:
        f = lambda t: modelo(t, r) - y
        th0, lo, hi = [a0, b0, e0, 0.8], [0, 0, e0 - semi, 0.3], [1, 1, e0 + semi, 3.0]
    else:
        f = lambda t: modelo([t[0], t[1], t[2], s_fija], r) - y
        th0, lo, hi = [a0, b0, e0], [0, 0, e0 - semi], [1, 1, e0 + semi]
    try:
        sol = least_squares(f, th0, bounds=(lo, hi))
    except ValueError:
        return None
    t = sol.x
    s = t[3] if s_fija is None else s_fija
    dof = max(1, len(y) - len(t))
    s2 = (sol.fun**2).sum() / dof
    try:
        cov = s2 * np.linalg.inv(sol.jac.T @ sol.jac)
        se = float(np.sqrt(cov[2, 2]))
    except np.linalg.LinAlgError:
        se = np.nan
    return float(t[2]), float(s), float(t[1] - t[0]), se


def perfiles(vias):
    """Perfiles (n_est, 2 lados, n_off) y metadatos por estación, leyendo cada hoja una vez."""
    imgs = [i for i in ciudad.imagenes() if i["fuente"] == "inegi"]
    est = []  # (via_idx, k, pos, nor)
    for vi, v in enumerate(vias):
        if v.linea is None or v.linea.length < 30:
            continue
        pos, t, nor, paso = _estaciones(v.linea, PASO_M)
        est.append((vi, pos, nor))
    P = [np.full((len(pos), 2, len(OFF)), np.nan, np.float32) for _, pos, _ in est]
    for im in imgs:
        with rasterio.open(im["ruta"]) as src:
            b = src.bounds
            caja = box(b.left + R_MAX + 2, b.bottom + R_MAX + 2, b.right - R_MAX - 2, b.top - R_MAX - 2)
            gris = None
            for j, (_, pos, nor) in enumerate(est):
                dentro = np.array([caja.contains(box(x, y, x, y)) for x, y in pos])
                dentro &= np.isnan(P[j][:, 0, 0])
                if not dentro.any():
                    continue
                if gris is None:
                    a = src.read([1, 2, 3]).astype(np.float32)
                    gris = a.mean(0) / (255.0 if a.max() > 1.5 else 1.0)
                tf = src.transform
                for s, sg in enumerate((1.0, -1.0)):
                    xy = pos[dentro][:, None, :] + sg * nor[dentro][:, None, :] * OFF[None, :, None]
                    col = (xy[..., 0] - tf.c) / tf.a - 0.5
                    fil = (xy[..., 1] - tf.f) / tf.e - 0.5
                    P[j][dentro, s] = ndi.map_coordinates(gris, [fil, col], order=1, mode="nearest")
    return est, P


def tramos(P_via):
    """Bloques de NTR estaciones consecutivas, por lado, con borde grueso del motor coherente (±TOL_M de la mediana)."""
    out = []
    n = len(P_via)
    for s in (0, 1):
        for i0 in range(0, n - NTR + 1, NTR):
            blq = P_via[i0 : i0 + NTR, s]
            ok = np.isfinite(blq).all(1)
            if ok.sum() < NMIN:
                continue
            e = np.array([borde_motor(p) if o else np.nan for p, o in zip(blq, ok)])
            if np.isfinite(e).sum() < NMIN:
                continue
            med = np.nanmedian(e)
            keep = np.isfinite(e) & (np.abs(e - med) <= TOL_M)
            if keep.sum() < NMIN:
                continue
            out.append((s, i0, blq[keep], e[keep]))
    return out


def procesar(tr, s_fija, rng):
    s, i0, blq, e_eng = tr
    prof = blq.mean(0)
    e0 = float(np.median(e_eng))
    lib = ajustar(prof, e0)
    if lib is None or lib[2] < 0.08:  # contraste insuficiente
        return None
    fij = ajustar(prof, e0, s_fija)
    if fij is None:
        return None
    n = len(blq)
    # bootstrap por bloques de 3 estaciones, s fija
    bs = []
    for _ in range(B):
        idx = np.concatenate([(rng.integers(0, n) + np.arange(3)) % n for _ in range(int(np.ceil(n / 3)))])[:n]
        r = ajustar(blq[idx].mean(0), fij[0], s_fija)
        if r is not None:
            bs.append(r[0])
    sig_bs = float(np.std(bs)) if len(bs) > 20 else np.nan
    # mitades par/impar
    ra, rb = ajustar(blq[0::2].mean(0), fij[0], s_fija), ajustar(blq[1::2].mean(0), fij[0], s_fija)
    d_half = (ra[0] - rb[0]) if ra and rb else np.nan
    # motor: mediana de bordes por mitad (misma partición)
    d_eng = float(np.median(e_eng[0::2]) - np.median(e_eng[1::2])) if n >= 4 else np.nan
    # una estación sola
    un = [ajustar(p, fij[0], s_fija) for p in blq]
    sig1 = np.nanstd([u[0] for u in un if u]) if sum(u is not None for u in un) > 3 else np.nan
    return dict(lado=s, i0=i0, n=n, e_fit=fij[0], e_libre=lib[0], s_libre=lib[1], contraste=lib[2],
                se_an=fij[3], sig_bs=sig_bs, d_half=d_half, d_eng=d_eng, sig1=sig1,
                sesgo_motor=float(np.median(e_eng) - fij[0]), disp_motor=float(np.std(e_eng)))


def oam_unica(todas, ruta="docs/evaluacion/banco/ref_oam_independiente.geojson"):
    """UNA comparación al final, sin ajustar nada: distancia eje→borde de la referencia estricta (calzada_segura OAM 2020)."""
    import geopandas as gpd
    from shapely.geometry import LineString, Point
    from shapely.ops import unary_union

    g = gpd.read_file(ruta)
    seg = unary_union(g[g["clase"] == "calzada_segura"].to_crs(config.CRS_CALCULO).geometry.make_valid())
    d = []
    for r in todas:
        ln = LineString([(r["x"], r["y"]), (r["x"] + r["nx"] * R_MAX, r["y"] + r["ny"] * R_MAX)])
        inter = ln.intersection(seg)
        piezas = [q for q in getattr(inter, "geoms", [inter]) if q.geom_type == "LineString" and not q.is_empty]
        piezas = [q for q in piezas if ln.project(Point(q.coords[0])) <= 1.0]  # tramo contiguo desde el eje
        if not piezas:
            continue
        ref = max(ln.project(Point(c)) for q in piezas for c in q.coords)
        if 3.0 <= ref < R_MAX - 1:
            d.append((r["e_fit"] - ref, r["e_fit"] + r["sesgo_motor"] - ref))
    d = np.array(d)
    print(f"OAM (única, sin ajustar): {len(d)} tramos-lado en ventana")
    if len(d):
        print(f"  ajuste − ref: mediana {np.median(d[:, 0]):+.2f} m, MAE {np.abs(d[:, 0]).mean():.2f} m | "
              f"motor − ref: mediana {np.median(d[:, 1]):+.2f} m, MAE {np.abs(d[:, 1]).mean():.2f} m")


def main(argv) -> int:
    csv = argv[argv.index("--csv") + 1] if "--csv" in argv else None
    nombres = [a for a in argv if not a.startswith("--") and a != csv] or [
        "Periférico Sur", "Bulevar Kino", "Bulevar Solidaridad"]
    rng = np.random.default_rng(0)
    todas = []
    for nom in nombres:
        corr = corridor.identificar(nom)
        est, P = perfiles(corr.vias)
        trs = []
        for (vi, pos, nor), Pv in zip(est, P):
            trs += [(vi, *t) for t in tramos(Pv)]
        # blur global (PSF) de ajustes libres con buen contraste, antes de fijarlo
        libres = []
        for t in trs:
            r = ajustar(t[3].mean(0), float(np.median(t[4])))
            if r and r[2] > 0.15 and 0.31 < r[1] < 2.99:
                libres.append(r[1])
        s_fija = float(np.median(libres)) if libres else 0.8
        res = []
        geo = {vi: (pos, nor) for vi, pos, nor in est}
        for vi, s, i0, blq, e_eng in trs:
            r = procesar((s, i0, blq, e_eng), s_fija, rng)
            if r:
                r["via"] = nom
                r["id"] = f"{vi}-{i0}"
                pos, nor = geo[vi]
                r["x"], r["y"] = pos[i0 + NTR // 2]
                r["nx"], r["ny"] = nor[i0 + NTR // 2] * (1.0, -1.0)[s]
                res.append(r)
        print(f"{nom}: tramos {len(res)}/{len(trs)}, s_psf mediana {s_fija:.2f} m (n={len(libres)})")
        todas += res
    if not todas:
        print("sin tramos"); return 1
    g = lambda k: np.array([r[k] for r in todas], float)
    ok = np.isfinite(g("d_half")) & np.isfinite(g("d_eng"))
    sig_split_fit = np.nanstd(g("d_half")) / 2  # (std(d)/√2 por mitad)/√2 a N completo
    sig_split_eng = np.nanstd(g("d_eng")) / 2
    mad = lambda x: 1.4826 * np.nanmedian(np.abs(x - np.nanmedian(x)))
    print(f"TOTAL tramos {len(todas)} (de {len(set(r['via'] for r in todas))} vías), N~{np.median(g('n')):.0f} est/tramo")
    print(f"σ_b bootstrap (mediana) {np.nanmedian(g('sig_bs')):.3f} m; analítico {np.nanmedian(g('se_an')):.3f} m")
    print(f"σ_b mitades par/impar: ajuste {sig_split_fit:.3f} m (MAD {mad(g('d_half'))/2:.3f}) | motor {sig_split_eng:.3f} m (MAD {mad(g('d_eng'))/2:.3f})")
    print(f"σ_1 estación sola (ajuste s fija) mediana {np.nanmedian(g('sig1')):.2f} m -> ganancia a N: x{np.nanmedian(g('sig1'))/np.nanmedian(g('sig_bs')):.1f} (√N={np.sqrt(np.median(g('n'))):.1f})")
    print(f"motor − ajuste: sesgo mediano {np.nanmedian(g('sesgo_motor')):+.2f} m, MAD {mad(g('sesgo_motor')):.2f} m; disp. intra-tramo motor {np.nanmedian(g('disp_motor')):.2f} m")
    ls = np.array([r["s_libre"] for r in todas if r["lado"] == 0]); rs = np.array([r["s_libre"] for r in todas if r["lado"] == 1])
    # simetría: bloques homólogos de lado 0 y 1 (mismo via,id)
    d = {}
    for r in todas:
        d.setdefault((r["via"], r["id"].split("-")[0], r["i0"]), {})[r["lado"]] = r
    pares = [(v[0], v[1]) for v in d.values() if 0 in v and 1 in v]
    ds = np.array([a["s_libre"] - b["s_libre"] for a, b in pares])
    print(f"simetría: {len(pares)} pares; s_L−s_R mediana {np.median(ds):+.2f} m, MAD {mad(ds):.2f} m (σ_s por lado ≈ MAD/√2={mad(ds)/np.sqrt(2):.2f})")
    if "--oam" in argv:
        oam_unica(todas)
    if csv:
        import csv as C
        with open(csv, "w", newline="") as f:
            w = C.DictWriter(f, fieldnames=list(todas[0])); w.writeheader(); w.writerows(todas)
    json.dump(dict(n=len(todas), sig_bs=float(np.nanmedian(g("sig_bs"))), sig_split_fit=float(sig_split_fit),
                   sig_split_eng=float(sig_split_eng), sig1=float(np.nanmedian(g("sig1"))),
                   sesgo_motor=float(np.nanmedian(g("sesgo_motor")))), sys.stdout)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
