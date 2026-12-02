"""v2: contrato GeoJSON (ancho_m total sin camellón) + error por calzada vs referencias (OAM 2020 / INEGI 2010 del motor).
Uso (raíz del repo): PYTHONPATH=. python calle_resumen.py <slug> <motor_inegi.json> [motor_oam.json]"""
import json, os, sys
import numpy as np
from pyproj import Transformer
from shapely.geometry import LineString, shape
from shapely.ops import transform

L2U = Transformer.from_crs(4326, 32612, always_xy=True)
U2L = Transformer.from_crs(32612, 4326, always_xy=True)
D = "data/recientes/calle"
LUM_CONCRETO = float(os.environ.get("LUM_CONCRETO", "999"))  # umbral V (0-255) de calzada clara; sin calibrar -> desactivado


def bordes(motor, estados=("fiable", "interpolado")):
    v = json.load(open(motor))["vialidades"][0]
    B = {}
    for f in v["bordes_imagen"]["features"]:
        pr = f["properties"]
        if pr["estado"] in estados:
            B.setdefault((pr["via_id"], pr["lado"]), []).append(transform(L2U.transform, shape(f["geometry"])))
    return B


def ref_calzada(e, B):
    """Ancho de la propia calzada (bordes izq/der de la misma vía), mediana de 5 cortes; descarta fuera de 5-18 m (una calzada)."""
    via = int(e["s"].split(":")[0]); n = np.array([-e["uy"], e["ux"]]); ws = []
    for o in (-10, -5, 0, 5, 10):
        c = np.array([e["x"] + o * e["ux"], e["y"] + o * e["uy"]])
        cut = LineString([c - 25 * n, c + 25 * n]); t = {}
        for lado in ("izq", "der"):
            pts = []
            for g in B.get((via, lado), []):
                i = cut.intersection(g)
                pts += [cut.project(q) for q in getattr(i, "geoms", [i]) if q.geom_type == "Point"]
            if pts: t[lado] = pts
        if len(t) == 2:
            ws.append(min(abs(a - b) for a in t["izq"] for b in t["der"]))
    w = float(np.median(ws)) if len(ws) >= 3 else None
    return w if w and 5 <= w <= 18 else None


def estadisticas(nombre, pares):
    if not pares:
        print(f"  {nombre}: n=0"); return
    a = np.array(pares); err = a[:, 0] / a[:, 1] - 1
    print(f"  {nombre}: n={len(a)} calzadas; mío {a[:,0].mean():.1f} m vs ref {a[:,1].mean():.1f} m; error mediano {np.median(err)*100:+.0f} %, "
          f"|error| mediano {np.median(abs(err))*100:.0f} %, dentro de ±10 %: {np.mean(abs(err)<.1)*100:.0f} %, ±20 %: {np.mean(abs(err)<.2)*100:.0f} %")


def main(slug, inegi, oam=None):
    ests = json.load(open(f"{D}/meta_{slug}.json")); res = json.load(open(f"{D}/res2_{slug}.json"))
    old = json.load(open(f"{D}/res_{slug}.json"))["filas"] if os.path.exists(f"{D}/res_{slug}.json") else None
    rows = list(zip(ests, res["filas"]))
    Bi, Bo = bordes(inegi), (bordes(oam) if oam else None)
    pi, po, pv1 = [], [], []
    for k, (e, r) in enumerate(rows):
        if not r["res"]: continue
        w = r["res"]["w"]
        ri = ref_calzada(e, Bi)
        if ri: pi.append((w, ri))
        if Bo:
            ro = ref_calzada(e, Bo)
            if ro: po.append((w, ro))
        if ri and old and old[k].get("anchos"): pv1.append((old[k]["anchos"][0], ri))
    nB = sum(1 for e, r in rows if e["sen"] == "B→A")
    ok = {s: sum(1 for e, r in rows if e["sen"] == s and r["res"]) for s in ("A→B", "B→A")}
    tot = {s: sum(1 for e, r in rows if e["sen"] == s) for s in ("A→B", "B→A")}
    lum = [np.median([l[0] for l in r["lum"]]) for e, r in rows if r["lum"]]
    print(f"{slug}: medidos A {ok['A→B']}/{tot['A→B']}, B {ok['B→A']}/{tot['B→A']}; tiempo {res['seg']:.0f}s RAM {res['ram_gb']:.1f}GB; h global {res['h_glob']:.2f} m")
    print(f"  luminancia V de calzada (P10/50/90): {np.percentile(lum,[10,50,90]).round(0) if lum else None}")
    estadisticas("v2 vs INEGI 2010 (calzada)", pi); estadisticas("v1 (h=1.5, 0°) vs INEGI 2010, mismas calzadas", pv1)
    if Bo: estadisticas("v2 vs OAM 2020 (calzada)", po)
    # contrato
    feats = []
    for e, r in rows:
        if e["sen"] != "A→B": continue
        pa = np.array([e["x"], e["y"]]); u = np.array([e["ux"], e["uy"]]); n = np.array([-u[1], u[0]])
        cands = [(np.hypot(f["x"] - pa[0], f["y"] - pa[1]), f, g) for f, g in rows if f["sen"] == "B→A"]
        cands = [c for c in cands if c[0] < 60]
        fb = min(cands, key=lambda c: c[0]) if cands else None
        ra, rb = r["res"], (fb[2]["res"] if fb else None)
        if not ra and not rb: continue
        lado = lambda x: None if not x else round(x["w"], 1)
        lum_ = [l[0] for rr in (r, fb[2] if fb else {"lum": []}) for l in rr["lum"]]
        p = {"metodo": "imagen", "material": "desconocido", "estacion": e["s"], "ancho_sentido_a_m": lado(ra), "ancho_sentido_b_m": lado(rb),
             "fecha_mas_reciente": max(r["fechas"] + (fb[2]["fechas"] if fb else [])), "n_fotos": len(r["fotos"]) + (len(fb[2]["fotos"]) if fb else 0),
             "luminancia_calzada": round(float(np.median(lum_)), 0) if lum_ else None}
        if lum_ and np.median(lum_) >= LUM_CONCRETO: p["material"] = "concreto"
        if ra and rb:
            pb = np.array([fb[1]["x"], fb[1]["y"]]); mid = (pa + pb) / 2
            t = ra["w"] + rb["w"]; sep = abs((pb - pa) @ n)
            p.update(ancho_m=round(t, 1), ancho_min_m=round(ra["p10"] + rb["p10"], 1), ancho_max_m=round(ra["p90"] + rb["p90"], 1),
                     camellon_m=round(max(0.0, sep - t / 2), 1), completo=True,
                     confianza=round(float(np.clip(0.1 * p["n_fotos"] - (ra["p90"] - ra["p10"] + rb["p90"] - rb["p10"]) / t * 0.5, 0.05, 0.7)), 2))
        else:
            mid = pa; w = ra or rb
            p.update(ancho_m=None, ancho_min_m=round(w["p10"], 1), ancho_max_m=round(w["p90"], 1), completo=False, confianza=0.05,
                     nota="solo una calzada con fotos propias (la otra sin foto ≤10 m)")
        ln = LineString([U2L.transform(*(mid - 25 * u)), U2L.transform(*(mid + 25 * u))])
        feats.append({"type": "Feature", "geometry": ln.__geo_interface__, "properties": p})
    # calzadas B sin pareja A (p. ej. Periférico): también se emiten
    os.makedirs("data/resultados/mapillary", exist_ok=True)
    json.dump({"type": "FeatureCollection", "features": feats}, open(f"data/resultados/mapillary/{slug}.geojson", "w"))
    print(f"  GeoJSON: {len(feats)} tramos, {sum(1 for f in feats if f['properties']['completo'])} con ancho total A+B")


if __name__ == "__main__":
    main(*sys.argv[1:])
