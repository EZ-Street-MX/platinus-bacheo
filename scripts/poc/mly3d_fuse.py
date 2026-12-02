"""PoC 3D Mapillary, etapa 2: segmentación + plano de suelo SfM -> celdas en suelo (UTM) -> ancho por tramo de 50 m.
Uso: mly3d_fuse.py <slug>  -> data/resultados/mapillary/<slug>_3d.geojson y <slug>_3d_cmp.json"""
import json, sys, glob, time
from datetime import datetime, timezone
from pathlib import Path
import numpy as np, pyproj
from shapely.geometry import LineString, Polygon, shape, mapping
from shapely.ops import transform, unary_union
sys.path.insert(0, str(Path(__file__).parent))
from mly3d_prep import eje_via, NOMBRES, TR, undist
CELL, RMAX, LAT = 0.3, 45.0, 35.0
HCAM = 1.5
U2G = pyproj.Transformer.from_crs(32612, 4326, always_xy=True)
CAR = {11, 12, 13, 14, 15, 16, 17, 18}  # clases dinámicas = desconocido (no cuentan como no-calzada)

def celdas(z, h, stride=2):
    lab = z["lab"]; H, W = lab.shape; R, C, n = z["R"], z["C"], z["n"]; c = float(C @ n) - h
    ys, xs = np.mgrid[int(H * 0.45):H:stride, 0:W:stride]; m = max(W, H); f = float(z["f"])
    x = (xs + .5 - W / 2) / m / f; y = (ys + .5 - H / 2) / m / f
    x, y = undist(x, y, float(z["k1"]), float(z["k2"]))
    d = (np.stack([x, y, np.ones_like(x)], -1).reshape(-1, 3)) @ R  # R^T d_cam por fila
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    nd = d @ n; lam = np.where(nd < -1e-3, (c - C @ n) / np.where(nd < -1e-3, nd, -1), -1)
    ok = (lam > 0) & (lam < RMAX)
    P = C + lam[ok, None] * d[ok]; l = lab[ys, xs].reshape(-1)[ok]
    E = P[:, 0] + float(z["E0"]); N = P[:, 1] + float(z["N0"])
    ix, iy = np.floor(E / CELL).astype(np.int64), np.floor(N / CELL).astype(np.int64)
    key = ix * 100_000_000 + iy
    desc = np.isin(l, list(CAR)); road = l == 0
    u, inv = np.unique(key, return_inverse=True)
    kn = np.bincount(inv, weights=~desc); rd = np.bincount(inv, weights=road)
    keep = kn > 0
    return u[keep], (rd[keep] / kn[keep]) >= 0.5

def desacuerdo(zs, h, tramo=None):
    """Calibración de h_cam por consistencia multi-vista: con poses SfM métricas, un h incorrecto desplaza la calzada proyectada de
    forma distinta en cada toma -> desacuerdo de la etiqueta calzada/no-calzada entre tomas en las mismas celdas del suelo."""
    K, Rr, I = [], [], []
    for i, z in enumerate(zs):
        k, r = celdas(z, h); K.append(k); Rr.append(r); I.append(np.full(len(k), i))
    K, Rr, I = map(np.concatenate, (K, Rr, I))
    u, inv = np.unique(K, return_inverse=True); n = np.bincount(inv); r = np.bincount(inv, weights=Rr)
    m = n >= 2
    if m.sum() < 500: return np.nan, int(m.sum())
    p = r[m] / n[m]; return float(np.mean(4 * p * (1 - p))), int(m.sum())

def fila(est, dbin):
    """est: array por bin lateral (-1 sin dato, 0 no calzada, 1 calzada). -> dict o None (fila no medible)"""
    n = len(est); e = est.copy(); idx = np.flatnonzero(e == 1)
    if len(idx) < 4: return None
    # rellenar huecos sin dato (<=3 m) entre calzada (vehículos/oclusión), con evidencia a ambos lados
    i = 0
    while i < n:
        if e[i] == -1:
            j = i
            while j < n and e[j] == -1: j += 1
            if i > 0 and j < n and e[i - 1] == 1 and e[j] == 1 and (j - i) * dbin <= 3.0: e[i:j] = 1
            i = j
        else: i += 1
    # cerrar huecos no-calzada < 0.9 m (líneas, juntas)
    i = 0
    while i < n:
        if e[i] == 0:
            j = i
            while j < n and e[j] == 0: j += 1
            if i > 0 and j < n and e[i - 1] == 1 and e[j] == 1 and (j - i) * dbin < 0.9: e[i:j] = 1
            i = j
        else: i += 1
    idx = np.flatnonzero(e == 1)
    a, b = idx[0], idx[-1]; k = int(round(1.0 / dbin))
    if a < k or b > n - 1 - k: return None
    if not (np.all(e[a - k:a] == 0) and np.all(e[b + 1:b + 1 + k] == 0)): return None  # bordes sin evidencia de no-calzada
    runs = np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)
    runs = [r for r in runs if len(r) * dbin >= 1.5]
    if not runs: return None
    gaps = [(runs[i][-1], runs[i + 1][0]) for i in range(len(runs) - 1)]
    cam = sum((g1 - g0 - 1) * dbin for g0, g1 in gaps)
    res = {"ancho": sum(len(r) * dbin for r in runs), "camellon": cam, "borde_i": a, "borde_d": b}
    if gaps:
        g0, g1 = max(gaps, key=lambda g: g[1] - g[0])
        if (g1 - g0 - 1) * dbin >= 1.5:
            res["izq"] = sum(len(r) for r in runs if r[-1] <= g0) * dbin; res["der"] = sum(len(r) for r in runs if r[0] >= g1) * dbin
    return res

def corre(slug):
    base = Path("data/recientes/mly3d") / slug
    eje = eje_via(NOMBRES[slug]); ntr = int(eje.length // TR)
    zs = [np.load(f) for f in sorted(glob.glob(str(base / "seg" / "*.npz")))]
    print("imágenes con plano", len(zs))
    allk, allr, alli = [], [], []
    for i, z in enumerate(zs):
        k, r = celdas(z, HCAM); allk.append(k); allr.append(r); alli.append(np.full(len(k), i))
    K, Rr, I = map(np.concatenate, (allk, allr, alli))
    u, inv = np.unique(K, return_inverse=True)
    seen = np.bincount(inv); road = np.bincount(inv, weights=Rr)
    ix, iy = u // 100_000_000, u % 100_000_000
    E, N = (ix + .5) * CELL, (iy + .5) * CELL
    # referencia INEGI 2010
    v = json.load(open(f"data/resultados/mapillary/{slug}_inegi.json"))["vialidades"][0]
    g2u = pyproj.Transformer.from_crs(4326, 32612, always_xy=True)
    gc = v["geometrias_categorias"]
    ref = unary_union([transform(g2u.transform, shape(gc[k]["geometry"] if "geometry" in gc[k] else gc[k])) for k in ("medido", "inferido") if gc.get(k)])
    inc = transform(g2u.transform, shape(gc["incierto"]["geometry"] if "geometry" in gc["incierto"] else gc["incierto"])) if gc.get("incierto") else None
    feats, cmp_ = [], []
    for k in range(ntr):
        a, b = k * TR, (k + 1) * TR
        p0, p1 = eje.interpolate(a), eje.interpolate(b); tv = np.array([p1.x - p0.x, p1.y - p0.y]); tv /= np.linalg.norm(tv)
        nv = np.array([-tv[1], tv[0]]); mid = np.array([(p0.x + p1.x) / 2, (p0.y + p1.y) / 2])
        s = (E - mid[0]) * tv[0] + (N - mid[1]) * tv[1]; d = (E - mid[0]) * nv[0] + (N - mid[1]) * nv[1]
        sel = (np.abs(s) <= TR / 2) & (np.abs(d) < LAT)
        rect = Polygon([mid + tv * -TR / 2 + nv * -LAT, mid + tv * TR / 2 + nv * -LAT, mid + tv * TR / 2 + nv * LAT, mid + tv * -TR / 2 + nv * LAT])
        ra = ref.intersection(rect).area / TR; ri = inc.intersection(rect).area / TR if inc is not None else 0
        # fotos que aportan al tramo
        fot = np.unique(I[np.isin(inv, np.flatnonzero(np.zeros(1)))]) if False else None
        rows = []
        if sel.sum() > 50:
            si = np.floor((s[sel] + TR / 2) / 1.0).astype(int); di = np.floor((d[sel] + LAT) / CELL).astype(int)
            nd = int(2 * LAT / CELL); S = np.zeros((int(TR), nd)); Rd = np.zeros((int(TR), nd))
            np.add.at(S, (np.clip(si, 0, int(TR) - 1), np.clip(di, 0, nd - 1)), seen[sel]); np.add.at(Rd, (np.clip(si, 0, int(TR) - 1), np.clip(di, 0, nd - 1)), road[sel])
            est = np.where(S > 0, (Rd / np.maximum(S, 1) >= 0.5).astype(int), -1)
            rows = [r for r in (fila(est[j], CELL) for j in range(int(TR))) if r]
        nimg = len({int(i) for i in np.unique(I[np.isin(K, u[sel])])}) if sel.any() else 0
        info = {"tramo": k, "s_ini_m": a, "n_filas": len(rows), "n_fotos": nimg, "ref_inegi_m": round(ra, 2), "ref_incierto_m": round(ri, 2)}
        if len(rows) >= 10 and nimg >= 1:
            w = np.array([r["ancho"] for r in rows]); wm = float(np.median(w))
            lo, hi = np.percentile(w, [10, 90]); cam = float(np.median([r["camellon"] for r in rows]))
            tt = [int(zs[j]["t"]) for j in range(len(zs)) if abs(float(zs[j]["s"]) - (a + b) / 2) < 60]
            fecha = datetime.fromtimestamp(max(tt) / 1000, timezone.utc).strftime("%Y-%m-%d") if tt else None
            conf = round(float(0.45 * min(len(rows) / 30, 1) + 0.25 * min(nimg / 4, 1) + 0.3 * (1 - min((hi - lo) / max(wm, 1), 1))), 2)
            pr = {"ancho_m": round(wm, 2), "ancho_min_m": round(float(lo), 2), "ancho_max_m": round(float(hi), 2), "fecha_mas_reciente": fecha,
                  "n_fotos": nimg, "metodo": "sfm", "confianza": conf, "camellon_m": round(cam, 2), "tramo": k, "s_ini_m": a}
            L = [r["izq"] for r in rows if "izq" in r]; Dr = [r["der"] for r in rows if "der" in r]
            if len(L) >= len(rows) / 2:
                pr["ancho_sentido_b_m"] = round(float(np.median(L)), 2); pr["ancho_sentido_a_m"] = round(float(np.median(Dr)), 2)
            ls = transform(U2G.transform, LineString([(p0.x, p0.y), (eje.interpolate((a + b) / 2).x, eje.interpolate((a + b) / 2).y), (p1.x, p1.y)]))
            feats.append({"type": "Feature", "geometry": mapping(ls), "properties": pr})
            info.update(ancho_m=pr["ancho_m"], err_m=round(wm - ra, 2), err_pct=round(100 * (wm - ra) / ra, 1) if ra > 0 else None)
        cmp_.append(info)
    return feats, cmp_

def main(slug):
    global HCAM
    t0 = time.time(); R = {}
    for h in (1.5, 1.2, 1.8):
        HCAM = h; R[h] = corre(slug)
    feats, cmp_ = R[1.5]; f12 = {f["properties"]["tramo"]: f for f in R[1.2][0]}; f18 = {f["properties"]["tramo"]: f for f in R[1.8][0]}
    for f in feats:
        p = f["properties"]; k = p["tramo"]
        if k in f12 and k in f18:
            lo, hi = f12[k]["properties"]["ancho_min_m"], f18[k]["properties"]["ancho_max_m"]
            p["ancho_min_m"], p["ancho_max_m"] = round(min(lo, p["ancho_min_m"]), 2), round(max(hi, p["ancho_max_m"]), 2)
        p["supuesto"] = "altura de cámara h=1.5 m (rango 1.2-1.8) NO medida: la nube SfM de Mapillary no fija el suelo"
        p["confianza"] = round(min(p["confianza"], 0.5), 2)
    out = Path("data/resultados/mapillary")
    json.dump({"type": "FeatureCollection", "features": feats}, open(out / f"{slug}_3d.geojson", "w"))
    json.dump(cmp_, open(out / f"{slug}_3d_cmp.json", "w"))
    med = [c for c in cmp_ if "ancho_m" in c]
    st = [c for c in med if c["ref_incierto_m"] < 0.5 and c["ref_inegi_m"] > 3]
    print(f"tramos {len(cmp_)} con fotos {sum(c['n_fotos']>0 for c in cmp_)} medibles {len(med)}, comparables {len(st)}; {time.time()-t0:.0f}s")
    for hh in (1.2, 1.5, 1.8):
        c2 = [c for c in R[hh][1] if "ancho_m" in c and c["ref_incierto_m"] < 0.5 and c["ref_inegi_m"] > 3 and c["err_pct"] is not None]
        if c2:
            e = np.array([c["err_pct"] for c in c2]); print("h", hh, "n", len(e), "err % mediana", np.median(e).round(1), "MAE", np.abs(e).mean().round(1))
if __name__ == "__main__": main(sys.argv[1])
