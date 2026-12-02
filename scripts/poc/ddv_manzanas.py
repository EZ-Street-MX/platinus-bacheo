"""PoC frente B: derecho de via (DdV) = distancia entre manzanas INEGI MGN 2020 a ambos lados del eje.

Uso: python -I scripts/poc/ddv_manzanas.py <dir_vector> <cache_mediciones_2010_o_''> [paso_m]
Compara DdV con el asfalto 2010 (poligonos clase 1 de cache-mediciones, si existe). No es verdad de campo.
Requiere data/recientes/vector/hmo_26{m,e}.gpkg (ver docs/research/alt-visores-vectoriales.md).
"""
import glob
import json
import sys

import geopandas as gpd
import numpy as np
from shapely import STRtree, from_wkb
from shapely.geometry import LineString, Point
from shapely.ops import unary_union

VIAS = {  # nombre -> (patron NOMVIAL exacto, nombre_osm en cache 2010 o None)
    "Solidaridad": ("Solidaridad", "Boulevard Solidaridad"),
    "Colosio": ("Luis Donaldo Colosio Murrieta", None),
    "Periferico Sur": ("Periférico Sur", "Periferico Sur"),
    "Navarrete": ("Juan Navarrete", "Navarrete"),
    "Morelos Norte": ("José María Morelos y Pavón", "Boulevard José María Morelos Norte"),
}
MAXD = 60.0  # m por lado


def asfalto_2010(cache, nombre_osm):
    if not (cache and nombre_osm):
        return None
    gs = []
    for f in glob.glob(f"{cache}/*.json"):
        d = json.load(open(f))
        if d.get("nombre_osm") == nombre_osm and "_poligonos_utm" in d and "1" in d["_poligonos_utm"]:
            gs.append(from_wkb(bytes.fromhex(d["_poligonos_utm"]["1"])))
    return unary_union(gs) if gs else None


def estaciones(lineas, paso):
    for ln in lineas:
        for s in np.arange(paso / 2, ln.length, paso):
            p = ln.interpolate(s)
            a, b = ln.interpolate(max(s - 3, 0)), ln.interpolate(min(s + 3, ln.length))
            t = np.array([b.x - a.x, b.y - a.y])
            if np.hypot(*t) < 1e-6:
                continue
            t /= np.hypot(*t)
            yield p, np.array([-t[1], t[0]])


def main(vd, cache, paso=10.0):
    man = gpd.read_file(f"{vd}/hmo_26m.gpkg")
    man = man[man.AMBITO == "Urbana"]
    eje = gpd.read_file(f"{vd}/hmo_26e.gpkg")
    tree = STRtree(man.geometry.values)
    ext = np.array([g.exterior if g.geom_type == "Polygon" else unary_union([p.exterior for p in g.geoms])
                    for g in man.geometry])
    out = {}
    for k, (pat, osm) in VIAS.items():
        lin = [g for g in eje[(eje.NOMVIAL == pat) & (~eje.TIPOVIAL.isin(["Cerrada", "Privada", "Retorno"]))].geometry for g in (g.geoms if g.geom_type.startswith("Multi") else [g])]
        asf = asfalto_2010(cache, osm)
        filas = []
        for p, n in estaciones(lin, paso):
            if len(tree.query(p, predicate="within")):  # eje dentro de manzana: desfase
                continue
            d = []
            for sg in (1, -1):
                r = LineString([p, Point(p.x + sg * n[0] * MAXD, p.y + sg * n[1] * MAXD)])
                idx = tree.query(r, predicate="intersects")
                d.append(min((r.intersection(ext[i]).distance(p) for i in idx), default=np.nan))
            ddv = d[0] + d[1]
            w = np.nan
            if asf is not None and np.isfinite(ddv):
                t = LineString([Point(p.x + n[0] * d[0], p.y + n[1] * d[0]), Point(p.x - n[0] * d[1], p.y - n[1] * d[1])])
                if asf.distance(p) < MAXD:
                    w = t.intersection(asf).length
            filas.append((ddv, w, asf is not None and asf.distance(p) < 1.5 * MAXD))
        if not filas:
            continue
        a = np.array([[f[0], f[1]] for f in filas], float)
        n_tot = len(a)
        ok = np.isfinite(a[:, 0])
        res = {"estaciones": n_tot, "paso_m": paso, "longitud_m": round(n_tot * paso),
               "con_manzana_ambos_lados_pct": round(100 * ok.mean(), 1)}
        if ok.any():
            v = a[ok, 0]
            res |= {"ddv_p10_p50_p90_m": [round(float(x), 1) for x in np.percentile(v, [10, 50, 90])],
                    "ddv_m2": round(float(v.sum() * paso)), "ddv_m2_por_m": round(float(v.mean()), 1)}
        ow = ok & np.isfinite(a[:, 1])
        if ow.sum() > 20:
            r = a[ow, 0] - a[ow, 1]
            res |= {"n_comparadas": int(ow.sum()), "asfalto2010_m_mediana": round(float(np.median(a[ow, 1])), 1),
                    "ddv_menos_asfalto_p10_p50_p90_m": [round(float(x), 1) for x in np.percentile(r, [10, 50, 90])],
                    "frac_asfalto_mediana": round(float(np.median(a[ow, 1] / a[ow, 0])), 3),
                    "asfalto_m2_2010": round(float(a[ow, 1].sum() * paso)),
                    "ddv_m2_mismas": round(float(a[ow, 0].sum() * paso)),
                    "mae_si_ddv_menos_const_m": round(float(np.mean(np.abs(r - np.median(r)))), 1)}
        out[k] = res
        print(k, json.dumps(res, ensure_ascii=False), flush=True)
    json.dump(out, open(f"{vd}/ddv_resultados.json", "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 10.0)
