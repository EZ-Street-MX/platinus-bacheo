"""PoC v2 nivel calle: ancho de calzada por estación (50 m) desde fotos Mapillary 2023+.
Detecciones semánticas de Mapillary (calzada, vehículos, isleta/camellón, bordillo) -> plano del suelo con cabeceo de
`computed_rotation` y altura de cámara por secuencia (ancho de autos detectados = 1.8 m). Luminancia de calzada para material.
Uso (raíz del repo con data/): MLY=... PYTHONPATH=. python calle_medir.py <slug> [h_defecto]"""
import base64, datetime, io, json, os, resource, sys, time
from concurrent.futures import ThreadPoolExecutor
import mapbox_vector_tile
import numpy as np, requests
from PIL import Image, ImageDraw
from pyproj import Transformer
from scipy.spatial.transform import Rotation as Rot

HDR = {"Authorization": "OAuth " + os.environ.get("MLY", "")}
G = "https://graph.mapillary.com/"
L2U = Transformer.from_crs(4326, 32612, always_xy=True)
D = "data/recientes/calle"
W0 = 1024
CAR_W = 1.8  # ancho típico de auto visto de frente/atrás (m)


def elegir(est, maxd=30.0, maxang=60.0, nmax=5):
    cand = []
    for im in est["imgs"]:
        g = im.get("computed_geometry")
        if not g or im.get("camera_type") not in ("perspective", None) or im.get("is_pano") or not im.get("computed_rotation"):
            continue
        x, y = L2U.transform(*g["coordinates"])
        d = np.hypot(x - est["x"], y - est["y"])
        hd = np.radians(im["computed_compass_angle"])
        ang = np.degrees(np.arccos(abs(np.sin(hd) * est["ux"] + np.cos(hd) * est["uy"])))
        if d <= maxd and ang <= maxang:
            cand.append((d + ang / 10, im, d, ang))
    cand.sort(key=lambda c: c[0])
    out = []
    for c in cand:
        if sum(c[1]["sequence"] == o[1]["sequence"] for o in out) < 2:
            out.append(c)
        if len(out) == nmax:
            break
    return out


def pitch_deg(im):
    """Elevación del eje óptico (negativa = mira hacia abajo) desde computed_rotation (OpenSfM, mundo ENU)."""
    return float(np.degrees(np.arcsin(Rot.from_rotvec(im["computed_rotation"]).as_matrix()[2][2])))


def det_cache(iid):
    p = f"{D}/det/{iid}.json"
    if os.path.exists(p):
        return json.load(open(p))
    for _ in range(3):
        try:
            r = requests.get(G + iid + "/detections", params={"fields": "value,geometry"}, headers=HDR, timeout=60).json()["data"]
            os.makedirs(f"{D}/det", exist_ok=True)
            json.dump(r, open(p, "w"))
            return r
        except Exception:  # noqa
            time.sleep(1)
    return []


def luminancia(im, road_flat):
    """Luminancia y saturación medianas de la calzada cercana (filas 72-92 % de la altura) en miniatura de 512 px."""
    p = f"{D}/img/{im['id']}.jpg"
    try:
        if not os.path.exists(p):
            os.makedirs(f"{D}/img", exist_ok=True)
            b = requests.get(im["thumb_2048_url"], timeout=60).content
            Image.open(io.BytesIO(b)).convert("RGB").resize((512, int(512 * im["height"] / im["width"]))).save(p, quality=85)
        a = np.asarray(Image.open(p).convert("HSV")).astype(float)
        H = a.shape[0]
        m = np.asarray(Image.fromarray(road_flat).resize((512, H))) > 0
        m[: int(.72 * H)] = False; m[int(.92 * H):] = False
        if m.sum() < 500:
            return None
        return float(np.median(a[..., 2][m])), float(np.median(a[..., 1][m]))
    except Exception:  # noqa
        return None


def procesar_imagen(im):
    """-> dict con máscaras (road, road_flat, isla), autos [(w_px, y_base, aspecto)], pitch, f_px, luminancia."""
    W, H = W0, int(W0 * im["height"] / im["width"])
    det = det_cache(im["id"])
    ms = {k: Image.new("L", (W, H), 0) for k in ("road", "flat", "isla")}
    ds = {k: ImageDraw.Draw(v) for k, v in ms.items()}
    cars = []
    for d in det:
        v = d["value"]
        if v == "construction--flat--road":
            tg = ("road", "flat")
        elif v.startswith("marking--") or v.startswith("object--vehicle--"):
            tg = ("road",)
        elif v in ("construction--flat--traffic-island", "construction--barrier--curb", "construction--flat--curb-cut"):
            tg = ("isla",)
        else:
            continue
        try:
            tile = mapbox_vector_tile.decode(base64.b64decode(d["geometry"]), default_options={"y_coord_down": True})
        except Exception:  # noqa
            continue
        for lay in tile.values():
            for f in lay["features"]:
                g = f["geometry"]
                polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]] if g["type"] == "Polygon" else []
                for rings in polys:
                    for k, ring in enumerate(rings):
                        pts = [(x / 4096 * W, y / 4096 * H) for x, y in ring]
                        for t in tg:
                            ds[t].polygon(pts, fill=255 if k == 0 else 0)
                        if v == "object--vehicle--car" and k == 0 and len(pts) > 3:
                            xs, ys = zip(*pts)
                            w, hh = max(xs) - min(xs), max(ys) - min(ys)
                            if min(xs) > 3 and max(xs) < W - 3 and w > 14 and hh > 0:
                                cars.append((w, max(ys), w / hh))
    r = {k: np.array(v) > 0 for k, v in ms.items()}
    r.update(cars=cars, pitch=pitch_deg(im), f=im["camera_parameters"][0] * max(W, H), H=H)
    r["lum"] = luminancia(im, np.array(ms["flat"]))
    return r


def h_imagen(r):
    """Altura de cámara a partir de autos de frente/atrás: h = 1.8 m * (y_base - y_horizonte) / ancho_px."""
    y0 = r["H"] / 2 + r["f"] * np.tan(np.radians(r["pitch"]))
    hs = [CAR_W * (yb - y0) / w for w, yb, asp in r["cars"] if 0.9 < asp < 1.9 and yb - y0 > 12]
    return hs


def puntos(mask, r, h, gx, gy, hd, step=4, zmax=30.0):
    """Píxeles de la máscara -> plano del suelo (con cabeceo) -> UTM (N,2)."""
    H, W = mask.shape
    th = np.radians(r["pitch"])
    y0 = H / 2 + r["f"] * np.tan(th)
    vv, uu = np.mgrid[int(max(y0 + 6, 0)):H:step, 0:W:step]
    m = mask[vv, uu]
    xc, yc = (uu[m] - W / 2) / r["f"], (vv[m] - H / 2) / r["f"]
    yp = yc * np.cos(th) - np.sin(th)
    zp = yc * np.sin(th) + np.cos(th)
    k = yp > 1e-3
    t = h / yp[k]
    Z, X = t * zp[k], t * xc[k]
    k2 = (Z > 0) & (Z <= zmax)
    Z, X = Z[k2], X[k2]
    return np.c_[gx + Z * np.sin(hd) + X * np.cos(hd), gy + Z * np.cos(hd) - X * np.sin(hd)]


def corrida(occ, i0, cell, tol=3.0):
    nt = int(tol / cell)
    j = np.flatnonzero(occ[i0 - nt:i0 + nt])
    if j.size == 0:
        return None
    i = i0 - nt + j[len(j) // 2]
    l = r = i
    while l > 0 and occ[l - 1]: l -= 1
    while r < len(occ) - 1 and occ[r + 1]: r += 1
    return l, r


def ancho_union(e, P, I, cell=0.25, win=10.0, nbin=8, tol=3.0):
    """P, I: puntos de calzada e isla/bordillo (UTM). Ancho de la corrida transversal que contiene el eje (±tol), mediana de sub-ventanas.
    camellón visible = isla/bordillo contiguo (≤2 m) más allá del borde de la corrida."""
    u = np.array([e["ux"], e["uy"]]); n = np.array([-e["uy"], e["ux"]]); o = np.array([e["x"], e["y"]])
    def marco(Q):
        d = Q - o
        return d @ u, d @ n
    a, c = marco(P); ai, ci = marco(I) if len(I) else (np.array([]), np.array([]))
    nc = int(80 / cell); i0 = nc // 2
    ws, cams = [], []
    for b in range(nbin):
        lo, hi = -win + b * 2 * win / nbin, -win + (b + 1) * 2 * win / nbin
        def occ_de(a_, c_):
            s = (a_ >= lo) & (a_ < hi)
            oc = np.zeros(nc, bool)
            ix = ((c_[s] + 40) / cell).astype(int)
            oc[ix[(ix >= 0) & (ix < nc)]] = True
            return np.convolve(oc, np.ones(5), "same") > 0
        occ = occ_de(a, c)
        run = corrida(occ, i0, cell, tol)
        if run is None:
            continue
        l, r = run
        ws.append((r - l + 1) * cell - 4 * cell)
        if len(ai):
            oi = occ_de(ai, ci)
            g = int(2 / cell)
            cl = oi[max(l - g, 0):l].any() and 0 or 0
            def ext(start, step):
                k = start; vacio = 0
                while 0 < k < nc - 1 and vacio < g and abs(k - start) < int(12 / cell):
                    vacio = 0 if oi[k] else vacio + 1
                    k += step
                return k
            # tramo de isla contiguo a cada lado
            side = []
            for edge, step in ((l - 1, -1), (r + 1, 1)):
                seg = oi[max(edge - g, 0):edge + 1] if step < 0 else oi[edge:edge + g + 1]
                if seg.any():
                    k = edge
                    while 0 < k < nc - 1 and oi[k]: k += step
                    side.append(abs(k - edge) * cell)
            cams.append(max(side) if side else 0.0)
    if len(ws) < 3:
        return None
    ws = np.array(ws)
    return {"w": float(np.median(ws)), "p10": float(np.percentile(ws, 10)), "p90": float(np.percentile(ws, 90)), "nsub": len(ws),
            "isla_vis": float(np.median(cams)) if cams else None}


if __name__ == "__main__":
    slug = sys.argv[1]
    hdef = float(sys.argv[2]) if len(sys.argv) > 2 else 1.5
    ests = json.load(open(f"{D}/meta_{slug}.json"))
    t0 = time.time()
    sel = [elegir(e) for e in ests]
    imgs = {c[1]["id"]: c[1] for s in sel for c in s}
    print("imágenes distintas", len(imgs), flush=True)
    with ThreadPoolExecutor(8) as ex:
        proc = dict(zip(imgs, ex.map(procesar_imagen, imgs.values())))
    print(f"procesadas {time.time()-t0:.0f}s", flush=True)
    # altura por secuencia
    hs = {}
    for i, r in proc.items():
        hs.setdefault(imgs[i]["sequence"], []).extend(h_imagen(r))
    gl = [x for v in hs.values() for x in v]
    h_glob = float(np.median(gl)) if len(gl) >= 10 else hdef
    h_seq = {s: (float(np.median(v)), len(v)) if len(v) >= 5 and 1.0 <= np.median(v) <= 2.2 else (h_glob, 0) for s, v in hs.items()}  # fuera de 1.0-2.2 m = estimación dudosa -> global
    hv = np.array([v[0] for v in h_seq.values() if v[1] >= 5])
    print(f"h global {h_glob:.2f} m ({len(gl)} autos); secuencias con h propia {len(hv)}/{len(h_seq)}: P10-P50-P90 {np.percentile(hv,[10,50,90]).round(2) if len(hv) else None}", flush=True)
    out = []
    for e, s in zip(ests, sel):
        row = {"s": e["s"], "sen": e["sen"], "fotos": [], "fechas": [], "lum": [], "h": []}
        P, I = [], []
        for c in s:
            im = c[1]; r = proc[im["id"]]
            g = L2U.transform(*im["computed_geometry"]["coordinates"]); hd = np.radians(im["computed_compass_angle"])
            h = h_seq[im["sequence"]][0]
            P.append(puntos(r["road"], r, h, g[0], g[1], hd)); I.append(puntos(r["isla"], r, h, g[0], g[1], hd))
            row["fotos"].append(im["id"]); row["h"].append(round(h, 2))
            row["fechas"].append(datetime.datetime.fromtimestamp(int(im["captured_at"]) / 1000, datetime.UTC).strftime("%Y-%m-%d"))
            if r["lum"]: row["lum"].append(r["lum"])
        res = ancho_union(e, np.vstack(P), np.vstack(I)) if P else None
        row["res"] = res
        out.append(row)
    json.dump({"h_glob": h_glob, "h_seq": h_seq, "filas": out, "seg": time.time() - t0,
               "ram_gb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6}, open(f"{D}/res2_{slug}.json", "w"))
    ok = sum(1 for r in out if r["res"])
    print("listo", f"{time.time()-t0:.0f}s", "RAM GB", round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6, 1), "medidos", ok, "de", len(out))
