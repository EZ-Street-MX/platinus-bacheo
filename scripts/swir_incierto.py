# ruff: noqa: E501, E402
"""Prueba SWIR (docs/research/swir-incierto.md): firmas asfalto/suelo S2 20 m, validación OAM y muestra visual.

Uso: nice python scripts/swir_incierto.py [motor=v8]. Imprime resultados y guarda data/resultados/swir_modelo.npz
(coeficientes) y docs/evaluacion/swir_pixeles.csv (resumen). Requiere data/imagenes/s2_swir_{2017_18,2025}.tif.
"""
from __future__ import annotations

import csv
import json
import sys
from math import sqrt
from pathlib import Path

import numpy as np
import rasterio
import shapely
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import from_origin
from shapely.geometry import shape
from shapely.ops import transform
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import StandardScaler

RAIZ = Path(__file__).resolve().parents[1]
import os

DATA = Path(os.environ.get("PLATINUS_DATA_DIR", RAIZ / "data"))
X0, Y1, W, H, PX, K = 483400.0, 3242400.0, 1900, 2445, 20.0, 5  # K = submuestreo 4 m
_A_UTM = Transformer.from_crs(4326, 32612, always_xy=True).transform
SAT = "cota_saturada:asfalto_mas_alla_de_ext"
PURO = float(os.environ.get("SWIR_PURO", "0.9"))  # 0.9 = prueba fijada; otro valor = exploratorio


def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"),) * 3
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, c - h, c + h


def fmt(k, n):
    p, lo, hi = wilson(k, n)
    return f"{100*p:.1f} % (IC95 {100*lo:.0f}–{100*hi:.0f}; {k}/{n})"


def rasgos(ruta):
    with rasterio.open(ruta) as r:
        b = r.read()
    b02, b04, b8a, b11, b12 = b
    with np.errstate(all="ignore"):
        ndbi = (b11 - b8a) / (b11 + b8a)
        bsi = ((b11 + b04) - (b8a + b02)) / ((b11 + b04) + (b8a + b02))
        r12 = b11 / b12
    f = np.stack([ndbi, bsi, r12, b12])
    f[:, ~np.isfinite(f).all(0)] = np.nan
    return f


def fino(geoms_ids, forma=(H * K, W * K)):
    """Raster fino 4 m (uint8) con el id (1..255) de cada geometría (el último gana)."""
    tr = from_origin(X0, Y1, PX / K, PX / K)
    sh = [(g, i) for g, i in geoms_ids if g is not None and not g.is_empty]
    if not sh:
        return np.zeros(forma, "uint8")
    return rasterize(sh, out_shape=forma, transform=tr, fill=0, dtype="uint8")


def fraccion(mascara_fina):
    return mascara_fina.reshape(H, K, W, K).mean((1, 3))


def centro(raster_fino):
    return raster_fino[K // 2::K, K // 2::K]


def geoms(g):
    if not g:
        return None
    if g.get("type") == "FeatureCollection":
        gs = [shapely.make_valid(transform(_A_UTM, shape(f["geometry"]))) for f in g["features"] if f.get("geometry")]
        return shapely.union_all(gs) if gs else None
    return transform(_A_UTM, shape(g))


def cargar_vias(motor):
    nombres, nucleo, suelo, sat = [], [], [], []
    for p in sorted((DATA / "resultados" / motor).glob("*.json")):
        d = json.loads(p.read_text())
        i = len(nombres) + 1
        nombres.append(p.stem)
        for v in d["vialidades"]:
            gc = v.get("geometrias_categorias") or {}
            med = geoms(gc.get("medido"))
            if med is not None:
                nucleo.append((shapely.make_valid(med).buffer(-5.0), i))
            rj = geoms(gc.get("rechazado"))
            if rj is not None:
                suelo.append((shapely.make_valid(rj), i))
            for ft in (gc.get("incierto") or {}).get("features", []):
                if ft["properties"].get("detalle") == SAT:
                    sat.append((shapely.make_valid(geoms(ft["geometry"])), i))
    return nombres, nucleo, suelo, sat


def entrenar(F, y, grupos):
    """Una regresión por compuesto. Devuelve (modelo, escalador, probs de validación cruzada por vía)."""
    if len(set(y)) < 2 or min(np.bincount(y)) < 5:
        raise SystemExit(f"firmas insuficientes (n asfalto={int((y==0).sum())}, suelo={int((y==1).sum())}): prueba indeterminada")
    sc = StandardScaler().fit(F)
    clf = LogisticRegression(class_weight="balanced", max_iter=1000).fit(sc.transform(F), y)
    cv = np.zeros(len(y))
    for a, b in GroupKFold(5).split(F, y, grupos):
        s2 = StandardScaler().fit(F[a])
        c2 = LogisticRegression(class_weight="balanced", max_iter=1000).fit(s2.transform(F[a]), y[a])
        cv[b] = c2.predict_proba(s2.transform(F[b]))[:, 1]
    return clf, sc, cv


def prob(clf, sc, F):
    ok = np.isfinite(F).all(1)
    p = np.full(len(F), np.nan)
    p[ok] = clf.predict_proba(sc.transform(F[ok]))[:, 1]
    return p


def main():
    motor = sys.argv[1] if len(sys.argv) > 1 else "v8"
    comp = {"2017_18": rasgos(DATA / "imagenes/s2_swir_2017_18.tif"), "2025": rasgos(DATA / "imagenes/s2_swir_2025.tif")}
    nombres, nucleo, suelo, sat = cargar_vias(motor)
    print(f"{len(nombres)} vías; núcleos {len(nucleo)}, rechazado {len(suelo)}, sat {len(sat)}")
    fn, fs, ft = (fino(x) for x in (nucleo, suelo, sat))
    frac = {"asf": fraccion(fn > 0), "suelo": fraccion(fs > 0), "sat": fraccion(ft > 0)}
    # exclusividad: un píxel puro de una clase no toca las otras
    pa = (frac["asf"] >= PURO) & (frac["suelo"] == 0) & (frac["sat"] == 0)
    ps = (frac["suelo"] >= PURO) & (frac["asf"] == 0) & (frac["sat"] == 0)
    pt = (frac["sat"] >= PURO) & (frac["asf"] == 0) & (frac["suelo"] == 0)
    gid = np.where(pa, centro(fn), np.where(ps, centro(fs), centro(ft)))
    print(f"píxeles puros 20 m: asfalto {pa.sum()}, suelo {ps.sum()}, incierto saturado {pt.sum()}")
    ok = np.ones((H, W), bool)
    for f in comp.values():
        ok &= np.isfinite(f).all(0)
    tr = pa & ok, ps & ok, pt & ok
    print(f"con dato S2 válido en ambos compuestos: asf {tr[0].sum()}, suelo {tr[1].sum()}, sat {tr[2].sum()}")
    ent = tr[0] | tr[1]
    y = tr[1][ent].astype(int)
    grupos = gid[ent]
    modelos, pcv = {}, {}
    print("\n== Discriminación interna (validación cruzada por vía; firmas, NO independiente) ==")
    for k, f in comp.items():
        F = f[:, ent].T
        clf, sc, cv = entrenar(F, y, grupos)
        modelos[k] = (clf, sc)
        pcv[k] = cv
        pr = cv >= 0.5
        tp, fp, fn_ = int((pr & (y == 1)).sum()), int((pr & (y == 0)).sum()), int((~pr & (y == 1)).sum())
        print(f"{k}: precisión suelo {fmt(tp, tp + fp)}; recall {fmt(tp, tp + fn_)}; coef {np.round(clf.coef_[0], 2)}")
    pr = (pcv["2017_18"] >= 0.5) & (pcv["2025"] >= 0.5)
    tp, fp, fn_ = int((pr & (y == 1)).sum()), int((pr & (y == 0)).sum()), int((~pr & (y == 1)).sum())
    print(f"AND: precisión suelo {fmt(tp, tp + fp)}; recall {fmt(tp, tp + fn_)}")

    def pred_suelo(mask):
        ps_ = [prob(*modelos[k], comp[k][:, mask].T) >= 0.5 for k in comp]
        return ps_[0] & ps_[1]

    def pred_k(mask, k):
        return prob(*modelos[k], comp[k][:, mask].T) >= 0.5

    # --- validación OAM
    print("\n== Validación independiente (a): ventana OAM 2020 ==")
    fc = json.loads((RAIZ / "docs/evaluacion/banco/ref_oam_independiente.geojson").read_text())
    cl = {"calzada_segura": [], "dudosa": [], "no_calzada": []}
    for f in fc["features"]:
        cl[f["properties"]["clase"]].append(shapely.make_valid(geoms(f["geometry"])))
    idc = {"calzada_segura": 1, "dudosa": 2, "no_calzada": 3}
    fr = {c: fraccion(fino([(shapely.union_all(g), idc[c])]) > 0) for c, g in cl.items()}
    pos_a = (fr["calzada_segura"] >= PURO) & ok
    pos_s = (fr["no_calzada"] >= PURO) & ok
    print(f"píxeles puros OAM: asfalto {pos_a.sum()}, no-asfalto {pos_s.sum()}")
    res = {}
    for nombre, fn_pred in (("AND", pred_suelo), ("2017_18", lambda m: pred_k(m, "2017_18")), ("2025", lambda m: pred_k(m, "2025"))):
        m = pos_a | pos_s
        p = np.zeros((H, W), bool)
        p[m] = fn_pred(m)
        tp, fp, fn_ = int((p & pos_s).sum()), int((p & pos_a).sum()), int((~p & pos_s & m).sum())
        res[nombre] = (tp, fp)
        print(f"OAM {nombre}: precisión suelo {fmt(tp, tp + fp)}; recall {fmt(tp, tp + fn_)}")

    # --- muestra visual
    print("\n== Validación independiente (b): muestra visual excesos_borde.csv ==")
    filas = [r for r in csv.DictReader(open(RAIZ / "docs/evaluacion/excesos_borde.csv")) if r["clase_visual"]]
    por = {}
    for r in filas:
        p0 = np.array([float(r["cx"]), float(r["cy"])])
        u = np.array([float(r["ux"]), float(r["uy"])])
        nn = np.array([-u[1], u[0]])
        sg = 1 if r["lado"] == "izq" else -1
        t0, t1 = float(r["tope_m"]), float(r["semi_v8"])
        pts = [p0 + t * u + sg * s * nn for t, s in ((-25, t0), (25, t0), (25, t1), (-25, t1))]
        por.setdefault(r["clase_visual"], []).append(shapely.Polygon(pts))
    for c, polys in por.items():
        fv = fraccion(fino([(shapely.union_all(polys), 1)]) > 0)
        pure = (fv >= PURO) & ok
        n = int(pure.sum())
        if n:
            s_ = pred_suelo(pure)
            print(f"  {c}: píxeles puros {n}; marcados suelo {int(s_.sum())} ({100*s_.mean():.0f} %)")
        else:
            print(f"  {c}: n filas {len(polys)}, 0 píxeles puros de 20 m (franja demasiado angosta)")

    # --- aplicación al incierto saturado
    print("\n== Incierto saturado (píxeles puros 20 m): ==")
    m = tr[2]
    s_and = pred_suelo(m)
    print(f"{m.sum()} px puros (={m.sum()*400:,.0f} m²); suelo (AND) {s_and.sum()} = {100*s_and.mean():.1f} %")
    for k in comp:
        print(f"  {k}: suelo {100*pred_k(m, k).mean():.1f} %")
    DATA.joinpath("resultados").mkdir(exist_ok=True)
    np.savez(DATA / "resultados" / "swir_modelo.npz", **{
        f"{k}_{n}": a for k, (clf, sc) in modelos.items()
        for n, a in (("coef", clf.coef_[0]), ("int", clf.intercept_), ("mu", sc.mean_), ("sd", sc.scale_))})
    return res


if __name__ == "__main__":
    main()
