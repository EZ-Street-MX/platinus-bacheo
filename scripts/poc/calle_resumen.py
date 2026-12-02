"""Une calzadas A/B por tramo de 50 m -> GeoJSON del contrato (ancho_m TOTAL sin camellón) y compara con el ancho total del motor (INEGI 2010).
Uso (raíz del repo): PYTHONPATH=. python calle_resumen.py <slug> <resultado_motor.json>"""
import json, sys
import numpy as np
from pyproj import Transformer
from shapely.geometry import LineString, Point, shape
from shapely.ops import transform

L2U = Transformer.from_crs(4326, 32612, always_xy=True)
U2L = Transformer.from_crs(32612, 4326, always_xy=True)
D = "data/recientes/calle"
LO, HI = 1.35 / 1.5, 1.75 / 1.5  # prior altura de cámara 1.35-1.75 m frente a h=1.5 supuesto


def ref_total(mid, n, u, geo, near):
    ws = []
    for o in (-10, -5, 0, 5, 10):
        c = mid + o * u
        corte = LineString([c - 40 * n, c + 40 * n]).intersection(geo)
        segs = [g for g in getattr(corte, "geoms", [corte]) if g.geom_type == "LineString" and g.length > 0]
        segs = [g for g in segs if any(g.distance(Point(p)) < 6 for p in near)]
        if segs:
            ws.append(sum(g.length for g in segs))
    return float(np.median(ws)) if len(ws) >= 3 else None


def main(slug, motor):
    ests = json.load(open(f"{D}/meta_{slug}.json"))
    res = json.load(open(f"{D}/res_{slug}.json"))
    geo = transform(L2U.transform, shape(json.load(open(motor))["vialidades"][0]["geometria"]))
    rows = [(e, r) for e, r in zip(ests, res["filas"])]
    B = [(e, r) for e, r in rows if e["sen"] == "B→A"]
    feats, cmp = [], []
    nA = 0
    for e, r in rows:
        if e["sen"] != "A→B":
            continue
        nA += 1
        pa = np.array([e["x"], e["y"]]); u = np.array([e["ux"], e["uy"]]); n = np.array([-u[1], u[0]])
        cand = [(np.hypot(f["x"] - pa[0], f["y"] - pa[1]), f, g) for f, g in B]
        cand = [c for c in cand if c[0] < 60]
        wa = r["anchos"][0] if r.get("anchos") else None
        fb = min(cand, key=lambda c: c[0]) if cand else None
        wb = fb[2]["anchos"][0] if fb and fb[2].get("anchos") else None
        if wa is None or wb is None:
            continue
        pb = np.array([fb[1]["x"], fb[1]["y"]]); mid = (pa + pb) / 2
        sep = abs((pb - pa) @ n)
        cam = max(0.0, sep - (wa + wb) / 2)
        tot = wa + wb
        lo = (r["ancho_p10"] + fb[2]["ancho_p10"]) * LO; hi = (r["ancho_p90"] + fb[2]["ancho_p90"]) * HI
        nf = len(r["fotos"]) + len(fb[2]["fotos"])
        fecha = max(r["fechas"] + fb[2]["fechas"])
        conf = float(np.clip(0.1 * nf - (hi - lo) / tot * 0.5, 0.05, 0.7))
        ln = LineString([U2L.transform(*(mid - 25 * u)), U2L.transform(*(mid + 25 * u))])
        feats.append({"type": "Feature", "geometry": ln.__geo_interface__, "properties": {
            "ancho_m": round(tot, 1), "ancho_min_m": round(lo, 1), "ancho_max_m": round(hi, 1), "fecha_mas_reciente": fecha, "n_fotos": nf,
            "metodo": "imagen", "confianza": round(conf, 2), "material": "desconocido",
            "ancho_sentido_a_m": round(wa, 1), "ancho_sentido_b_m": round(wb, 1), "camellon_m": round(cam, 1), "estacion": e["s"]}})
        rf = ref_total(mid, n, u, geo, [pa, pb])
        if rf:
            cmp.append((tot, rf, lo, hi))
    import os
    os.makedirs("data/resultados/mapillary", exist_ok=True)
    json.dump({"type": "FeatureCollection", "features": feats}, open(f"data/resultados/mapillary/{slug}.geojson", "w"))
    sa = sum(1 for e, r in rows if e["sen"] == "A→B" and r.get("anchos"))
    sb = sum(1 for e, r in rows if e["sen"] == "B→A" and r.get("anchos"))
    print(f"{slug}: tramos A→B {nA}; con medición A {sa}, B {sb}/{len(B)}; tramos con ancho total {len(feats)} ({100*len(feats)/max(nA,1):.0f} %)")
    print(f"  tiempo {res['seg']:.0f}s RAM {res['ram_gb']:.1f}GB h={res['h_cam_m']}")
    if cmp:
        a = np.array(cmp); err = a[:, 0] / a[:, 1] - 1
        inside = np.mean((a[:, 1] >= a[:, 2]) & (a[:, 1] <= a[:, 3]))
        print(f"  vs referencia INEGI 2010 (n={len(a)}): error rel. mediana {np.median(err)*100:+.0f} %, |err| mediana {np.median(abs(err))*100:.0f} %, "
              f"P25-P75 {np.percentile(err,25)*100:+.0f}..{np.percentile(err,75)*100:+.0f} %, dentro de ±20 %: {np.mean(abs(err)<.2)*100:.0f} %, ref dentro de [min,max]: {inside*100:.0f} %")
        print(f"  ancho medio mío {a[:,0].mean():.1f} m vs ref {a[:,1].mean():.1f} m; ratio de medianas {np.median(a[:,0])/np.median(a[:,1]):.2f}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
