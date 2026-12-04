# ruff: noqa: E501
"""Prueba del límite de manzana (docs/research/limite-manzanas.md): asfalto de v8 dentro de manzana a > X m del borde.

Uso: python scripts/limite_manzanas_eval.py [X_m=5] [motor=v8]. Escribe docs/evaluacion/limite_manzanas_por_via.csv
(solo con el X por omisión) e imprime la validación (muestra visual, OAM, Colosio). Referencias: ver el documento.
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform

RAIZ = Path(__file__).resolve().parents[1]
RES = RAIZ / "data" / "resultados"
MGN = RAIZ / "data" / "recientes" / "vector" / "hmo_26m.gpkg"
_A_UTM = Transformer.from_crs(4326, 32612, always_xy=True).transform


def interior(x_m: float):
    man = gpd.read_file(MGN)
    man = man[man.AMBITO == "Urbana"]
    return shapely.union_all([g.buffer(-x_m) for g in man.geometry if not g.buffer(-x_m).is_empty])


def geoms(g):
    if not g:
        return []
    return [transform(_A_UTM, shape(g))]


def medinf_por_via(motor: str) -> dict[str, shapely.Geometry]:
    out = {}
    for p in sorted((RES / motor).glob("*.json")):
        gs = []
        for v in json.loads(p.read_text()).get("vialidades", []):
            gc = v.get("geometrias_categorias") or {}
            for c in ("medido", "inferido"):
                gs += geoms(gc.get(c))
        out[p.stem] = shapely.union_all(gs) if gs else shapely.Polygon()
    return out


def por_via(motor, inte, escribir):
    nom = {}
    for m in (RES / motor).glob("*.meta"):
        nom[m.stem] = json.loads(m.read_text()).get("nombre", m.stem)
    filas, tot = [], [0.0, 0.0]
    for slug, g in medinf_por_via(motor).items():
        d = g.intersection(inte).area
        filas.append((nom.get(slug, slug), round(g.area), round(d), round(100 * d / g.area, 2) if g.area else 0))
        tot[0] += g.area
        tot[1] += d
    filas.sort(key=lambda f: -f[2])
    if escribir:
        with open(RAIZ / "docs/evaluacion/limite_manzanas_por_via.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["via", "medido_inferido_m2", "dentro_manzana_m2", "pct"])
            w.writerows(filas)
    print(f"TOTAL medido+inferido {tot[0]:,.0f} m2; dentro de manzana >X: {tot[1]:,.0f} m2 ({100*tot[1]/tot[0]:.2f} %)")
    print("top:", [(f[0], f[2], f[3]) for f in filas[:6]])


def muestra(inte):
    filas = [r for r in csv.DictReader(open(RAIZ / "docs/evaluacion/excesos_borde.csv")) if r["clase_visual"]]
    tot, disp, fr = Counter(), Counter(), []
    for r in filas:
        p = np.array([float(r["cx"]), float(r["cy"])])
        u = np.array([float(r["ux"]), float(r["uy"])])
        nn = np.array([-u[1], u[0]])
        signo = 1 if r["lado"] == "izq" else -1
        tope, sb = float(r["tope_m"]), float(r["semi_v8"])
        ds = np.arange(tope + 0.5, sb, 1.0)
        if len(ds) == 0:
            continue
        pts = np.array([p + t * u + signo * s * nn for t in np.arange(-25, 25.1, 5) for s in ds])
        f = float(shapely.contains_xy(inte, pts[:, 0], pts[:, 1]).mean())
        c = r["clase_visual"]
        tot[c] += 1
        if f >= 0.5:
            disp[c] += 1
        fr.append((c, f))
    print("muestra n =", sum(tot.values()))
    for c in tot:
        print(f"  {c[:60]:60s} n={tot[c]:3d} dispara={disp[c]:3d} ({100*disp[c]/tot[c]:.0f} %)")
    return tot, disp


def oam(motor, inte, inte_x=5.0):
    fc = json.loads((RAIZ / "docs/evaluacion/banco/ref_oam_independiente.geojson").read_text())
    por = {"calzada_segura": [], "dudosa": [], "no_calzada": []}
    for f in fc["features"]:
        por[f["properties"]["clase"]].append(shapely.make_valid(transform(_A_UTM, shape(f["geometry"]))))
    seg, dud, neg = (shapely.union_all(por[k]) for k in ("calzada_segura", "dudosa", "no_calzada"))
    valido = shapely.union_all([seg, dud, neg])
    # Periférico Sur (única vía de la ventana OAM) no está entre las 51 de v8: se usa v7 (v8 mide igual, ver HANDOFF)
    pred = shapely.make_valid(medinf_por_via("v7")["periferico-sur"]).intersection(shapely.make_valid(valido))
    print(f"OAM: proxy v7 periferico-sur (v8 no tiene esa vía); X={inte_x}")
    exc = pred.intersection(inte)
    pred9 = pred.difference(inte)
    print(f"OAM: v8 pred en huella {pred.area:,.0f} m2; excluiría {exc.area:,.0f}; de ellos calzada_segura {exc.intersection(seg).area:,.0f}, dudosa {exc.intersection(dud).area:,.0f}, no_calzada {exc.intersection(neg).area:,.0f}")
    for nombre, pos, val in (("estricta", seg, shapely.make_valid(valido).difference(dud)), ("liberal", seg.union(dud), valido)):
        r = {}
        for et, pr in (("v8", pred), ("v9", pred9)):
            a, b = pr.intersection(val), pos.intersection(val)
            r[et] = (a.intersection(b).area / a.union(b).area, a.intersection(b).area / b.area, b.area)
        print(f"  {nombre}: IoU v8 {r['v8'][0]:.4f} -> v9 {r['v9'][0]:.4f}; recall {r['v8'][1]:.4f} -> {r['v9'][1]:.4f}; ref pos {r['v8'][2]:,.0f} m2")


def colosio(motor, inte):
    g = medinf_por_via(motor)
    for slug, geo in g.items():
        if "colosio" in slug:
            print(f"Colosio ({slug}) toda la vía: {geo.area:,.0f} m2, dentro de manzana {geo.intersection(inte).area:,.0f}")


if __name__ == "__main__":
    x = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
    motor = sys.argv[2] if len(sys.argv) > 2 else "v8"
    print(f"X = {x} m, motor {motor}")
    inte = interior(x)
    por_via(motor, inte, x == 5.0 and motor == "v8")
    muestra(inte)
    oam(motor, inte, x)
    colosio(motor, inte)
