"""Estimado reciente de tramos 'no visibles en 2010' (obra posterior). NO es medición ni se suma a "medido".

Uso: python scripts/vias_nuevas.py [--motor v4] [--solo slug ...]
Entradas (data/resultados): <motor>/<slug>.json, sentinel2/<slug>.geojson, mapillary/<slug>.geojson;
compuesto S2 'ahora' (data/sentinel2/compuesto_ahora_*.npz); MGN 2020 (PLATINUS_MGN_DIR o data/recientes/vector/hmo_26m.gpkg).
Salidas: data/resultados/reciente/<slug>.geojson, data/resultados/<motor>_reciente/<slug>.json, docs/evaluacion/vias_nuevas.csv
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import re
from pathlib import Path

import numpy as np
from pyproj import Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform as stransform
from shapely.ops import unary_union

from platinus import config
from platinus.vias_nuevas import DETALLES, AnchoS2, ddv_tramo, estimar, m2_intervalo, repartir

T_UTM = Transformer.from_crs(4326, 32612, always_xy=True).transform
T_LL = Transformer.from_crs(32612, 4326, always_xy=True).transform
RES = config.DATA_DIR / "resultados"


def _utm(g):
    return stransform(T_UTM, g)


def cargar_s2():
    """Compuesto 'ahora' -> (cubo (5,H,W) 0-1, x0, y1)."""
    ruta = sorted(glob.glob(str(config.DATA_DIR / "sentinel2" / "compuesto_ahora_*.npz")))[-1]
    x0, y1 = (float(v) for v in re.search(r"ahora_(\d+)_(\d+)_", ruta).groups())
    z = np.load(ruta)
    cubo = np.stack([z[b] for b in ("B02", "B03", "B04", "B08", "B11")]).astype("float32")
    if np.nanmax(cubo) > 2:
        cubo = cubo / 10000.0
    return cubo, x0, y1


def endmiembros(cubo, x0, y1, lineas, seed=0):
    """asfalto = 30 % más oscuro (NDVI<0.12) sobre ejes OSM; vegetación; suelo y concreto por k-means (como el PoC)."""
    nd = (cubo[3] - cubo[2]) / (cubo[3] + cubo[2] + 1e-9)
    B = cubo.reshape(5, -1).T
    ndr = nd.ravel()
    ok = np.isfinite(B).all(1)
    pts = []
    for ln in lineas:
        for s in np.arange(0, ln.length, 10):
            p = ln.interpolate(s)
            c, r = int((p.x - x0) / 10), int((y1 - p.y) / 10)
            if 0 <= r < cubo.shape[1] and 0 <= c < cubo.shape[2] and ok[r * cubo.shape[2] + c] and nd[r, c] < 0.12:
                pts.append(B[r * cubo.shape[2] + c])
    pts = np.array(pts)
    br = pts.mean(1)
    asf = np.median(pts[br < np.percentile(br, 30)], axis=0)
    veg = np.median(B[ok & (ndr > 0.35)], axis=0)
    rng = np.random.default_rng(seed)
    cand = np.where(ok & (ndr < 0.15))[0]
    X = B[rng.choice(cand, min(40000, len(cand)), replace=False)]
    C = X[rng.choice(len(X), 7, replace=False)]
    for _ in range(30):
        lab = ((X[:, None] - C[None]) ** 2).sum(2).argmin(1)
        C = np.array([X[lab == i].mean(0) if (lab == i).any() else C[i] for i in range(7)])
    lejos = [i for i in range(7) if np.linalg.norm(C[i] - asf) > 0.04]
    suelo = max(lejos, key=lambda i: (lab == i).sum())
    conc = max([i for i in lejos if (lab == i).sum() > 300] or lejos, key=lambda i: C[i].mean())
    return np.stack([asf, veg, C[suelo], C[conc]])


def cargar_mgn():
    import geopandas as gpd
    from shapely import STRtree

    d = Path(os.getenv("PLATINUS_MGN_DIR") or config.DATA_DIR / "recientes" / "vector")
    man = gpd.read_file(d / "hmo_26m.gpkg")
    man = man[man.AMBITO == "Urbana"]
    if man.crs is not None and man.crs.to_epsg() != 32612:
        man = man.to_crs(32612)
    ext = np.array([g.exterior if g.geom_type == "Polygon" else unary_union([p.exterior for p in g.geoms]) for g in man.geometry])
    return STRtree(ext), ext


def tramos_s2(slug):
    f = RES / "sentinel2" / f"{slug}.geojson"
    if not f.exists():
        return []
    out = []
    for ft in json.loads(f.read_text())["features"]:
        p = ft["properties"]
        out.append((_utm(shape(ft["geometry"])), p))
    return out


def mly_por_tramo(slug):
    f = RES / "mapillary" / f"{slug}.geojson"
    if not f.exists():
        return {}
    out = {}
    for ft in json.loads(f.read_text())["features"]:
        p = ft["properties"]
        if not p.get("estacion") or (p.get("fecha_mas_reciente") or "") < "2023":
            continue
        vid, off = p["estacion"].rsplit(":", 1)
        out[f"{vid}:{int(off) // 50 * 50}"] = p
    return out


def procesar(slug, motor, ctx):
    d = json.loads((RES / motor / f"{slug}.json").read_text())
    polys = []
    for v in d["vialidades"]:
        gcat = v["geometrias_categorias"]
        for ft in [*gcat["incierto"]["features"], *(gcat.get("rechazado") or {}).get("features", [])]:
            p = ft["properties"]
            if p.get("causa") == "sin_calzada_visible":
                continue  # terreno sin calzada visible: no se estima una vía que la imagen no muestra
            if p.get("detalle") in DETALLES:
                polys.append((_utm(shape(ft["geometry"])), p))
    if not polys:
        return None
    tr = tramos_s2(slug)
    mly = mly_por_tramo(slug)
    lineas = [t[0] for t in tr]
    cache = {}
    filas, feats = [], []
    for g, p in polys:
        origen = "tramo_largo" if "tramo_largo" in p["detalle"] else "via_no_visible"
        partes, resto = repartir(g, lineas)
        if resto is not None and resto.area >= 0.5:
            filas.append({"origen": origen, "tramo": None, "area_inc": resto.area, "fuente": "sin_tramo", "est": {}})
        for i, trozo in partes:
            ln, tp = tr[i]
            k = tp["tramo"]
            if k not in cache:
                s2 = ctx["s2"].ancho(ln) if ctx.get("s2") else None
                if s2:
                    s2["fecha"] = tp.get("fecha_despues")
                dd = ddv_tramo(ln, *ctx["mgn"]) if ctx.get("mgn") else None
                cache[k] = (s2, dd)
            s2, dd = cache[k]
            est = estimar(tp["sentido"], mly.get(k), s2, dd, tp.get("clase"), origen)
            largo = min(50.0, ln.intersection(trozo.buffer(8)).length) or 0.0
            fila = {"origen": origen, "tramo": k, "area_inc": trozo.area, "clase_s2": tp.get("clase"), "est": est, "largo": largo}
            if est:
                iv = m2_intervalo(est, largo)
                tope = trozo.area  # el estimado reemplaza el incierto: no puede exceder su huella
                fila["m2"] = {a: (None if v is None else round(min(v, tope), 1)) for a, v in iv.items()}
                feats.append({"type": "Feature", "geometry": mapping(stransform(T_LL, trozo)),
                              "properties": {"origen": origen, "tramo": k, "clase_s2": tp.get("clase"), "sentido": tp["sentido"],
                                             "area_incierto_m2": round(trozo.area, 1), **est, **fila["m2"],
                                             "nota": "Estimado reciente (no medición 2010)"}})
            filas.append(fila)
    return filas, feats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--motor", default="v4")
    ap.add_argument("--solo", nargs="*")
    a = ap.parse_args()
    slugs = a.solo or sorted(Path(f).stem for f in glob.glob(str(RES / a.motor / "*.json")))
    # solo vías con capa S2 (necesaria para dividir en tramos de 50 m)
    cubo, x0, y1 = cargar_s2()
    ejes = [t[0] for s in glob.glob(str(RES / "sentinel2" / "*.geojson")) for t in tramos_s2(Path(s).stem)]
    ctx = {"s2": AnchoS2(cubo, x0, y1, endmiembros(cubo, x0, y1, ejes), 10.0)}
    try:
        ctx["mgn"] = cargar_mgn()
    except Exception as e:  # sin MGN: solo se omite la cota
        print("sin MGN:", e)
    sal_g, sal_j = RES / "reciente", RES / f"{a.motor}_reciente"
    sal_g.mkdir(exist_ok=True)
    sal_j.mkdir(exist_ok=True)
    csv_rows = []
    for slug in slugs:
        r = procesar(slug, a.motor, ctx)
        if r is None:
            continue
        filas, feats = r
        tot = sum(f["area_inc"] for f in filas)
        sin_evidencia = [f for f in filas if f["est"].get("estado") == "sin_evidencia_calzada"]
        conv = [f for f in filas if f.get("m2", {}).get("area_m2") is not None]
        m2_sin_evidencia = round(sum(f["area_inc"] for f in sin_evidencia), 1)
        m2_muy_baja = round(sum(f["m2"]["area_m2"] for f in conv if f["est"].get("confianza") == "muy_baja"), 1)
        por_f = {}
        for f in conv:
            q = por_f.setdefault(f["est"]["fuente"], dict(area_incierto_m2=0.0, area_m2=0.0, area_min_m2=0.0, area_max_m2=0.0))
            q["area_incierto_m2"] += f["area_inc"]
            for k in ("area_m2", "area_min_m2", "area_max_m2"):
                q[k] += f["m2"][k]
        solo_cota = sum(
            f["area_inc"] for f in filas
            if f.get("m2", {}).get("area_max_m2") is not None and f["m2"]["area_m2"] is None
        )
        res = {"via": slug, "motor_base": a.motor, "nota": "Estimado reciente (no medición 2010); no se suma a medido",
               "incierto_afectado_m2": round(tot, 1), "convertido_a_estimado_m2": round(sum(f["area_inc"] for f in conv), 1),
               "solo_cota_m2": round(solo_cota, 1), "m2_sin_evidencia_calzada": m2_sin_evidencia,
               "m2_estimados_muy_baja_confianza": m2_muy_baja, "por_fuente": {k: {a_: round(v, 1) for a_, v in q.items()} for k, q in por_f.items()},
               "intervalo_m2": [round(sum(q["area_min_m2"] for q in por_f.values()), 1), round(sum(q["area_max_m2"] for q in por_f.values()), 1)]}
        (sal_j / f"{slug}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
        (sal_g / f"{slug}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False))
        cm = sum(f["area_inc"] for f in conv if f["est"]["fuente"] == "mapillary")
        cs = sum(f["area_inc"] for f in conv if f["est"]["fuente"] == "sentinel2_desmezcla")
        csv_rows.append([slug, round(tot), round(cm), round(cs), round(solo_cota), res["intervalo_m2"][0],
                         round(sum(q["area_m2"] for q in por_f.values())), res["intervalo_m2"][1],
                         m2_sin_evidencia, m2_muy_baja])
        print(slug, csv_rows[-1][1:], flush=True)
    out = Path("docs/evaluacion/vias_nuevas.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["via", "m2_afectados_incierto", "m2_cubiertos_mapillary", "m2_cubiertos_s2", "m2_solo_cota_ddv",
                    "estimado_min_m2", "estimado_m2", "estimado_max_m2",
                    "m2_sin_evidencia_calzada", "m2_estimados_muy_baja_confianza"])
        w.writerows(csv_rows)
        w.writerow(["TOTAL"] + [sum(r[i] for r in csv_rows) for i in range(1, 10)])


if __name__ == "__main__":
    main()
