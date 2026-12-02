"""PoC real: ancho de calzada por estación desde fotos Mapillary 2023+ (SegFormer + plano del suelo) vs referencia INEGI/OAM del motor.
Uso (raíz del repo con data/): PYTHONPATH=. python calle_medir.py <slug> <resultado_motor.json> [h_cam_m]
Ancho = h * k, k = pendiente de (x_der - x_izq) vs fila (recta de calzada) -> no depende de focal ni de horizonte."""
import json, os, sys, time, resource
import base64
import mapbox_vector_tile
import numpy as np, requests
from PIL import Image, ImageDraw
from shapely.geometry import LineString, Point, shape
from shapely.ops import transform, unary_union
from pyproj import Transformer
HDR = {"Authorization": "OAuth " + os.environ.get("MLY", "")}
G = "https://graph.mapillary.com/"
L2U = Transformer.from_crs(4326, 32612, always_xy=True)
D = "data/recientes/calle"
ESTADOS = os.environ.get("ESTADOS", "fiable,interpolado").split(",")


def elegir(est, maxd=30.0, maxang=60.0, nmax=5):
    """Mejor foto: perspectiva, cercana, rumbo alineado con la vía (en cualquier sentido)."""
    cand = []
    for im in est["imgs"]:
        g = im.get("computed_geometry")
        if not g or im.get("camera_type") not in ("perspective", None) or im.get("is_pano"):
            continue
        x, y = L2U.transform(*g["coordinates"])
        d = np.hypot(x - est["x"], y - est["y"])
        hd = np.radians(im["computed_compass_angle"])
        ang = np.degrees(np.arccos(abs(np.sin(hd) * est["ux"] + np.cos(hd) * est["uy"])))
        if d <= maxd and ang <= maxang:
            cand.append((d + ang / 10, im, d, ang))
    cand.sort(key=lambda c: c[0])
    out = []
    for c in cand:  # hasta nmax fotos, ≤2 por secuencia
        if sum(c[1]["sequence"] == o[1]["sequence"] for o in out) < 2:
            out.append(c)
        if len(out) == nmax:
            break
    return out


def mascara(iid, W=1024):
    """Máscara de calzada desde las detecciones semánticas de Mapillary (sin bajar píxeles).
    Calzada = construction--flat--road + marcas viales/cruces/tapas + vehículos (oclusión)."""
    info = requests.get(G + iid, params={"fields": "width,height"}, headers=HDR, timeout=40).json()
    det = requests.get(G + iid + "/detections", params={"fields": "value,geometry"}, headers=HDR, timeout=60).json()["data"]
    H = int(W * info["height"] / info["width"])
    im = Image.new("L", (W, H), 0)
    dr = ImageDraw.Draw(im)
    for d in det:
        v = d["value"]
        if not (v == "construction--flat--road" or v.startswith("marking--") or v.startswith("object--vehicle--")):
            continue
        tile = mapbox_vector_tile.decode(base64.b64decode(d["geometry"]), default_options={"y_coord_down": True})
        for lay in tile.values():
            for f in lay["features"]:
                g = f["geometry"]
                polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]] if g["type"] == "Polygon" else []
                for rings in polys:
                    for k, ring in enumerate(rings):
                        dr.polygon([(x / 4096 * W, y / 4096 * H) for x, y in ring], fill=255 if k == 0 else 0)
    return np.array(im) > 0


def puntos_suelo(road, f_norm, h, gx, gy, hd, step=4, zmax=30.0):
    """Píxeles de calzada -> plano del suelo (cámara nivelada, altura h) -> UTM. Devuelve (N,2)."""
    H, W = road.shape
    f = f_norm * max(W, H)
    vv, uu = np.mgrid[int(H / 2 + 8):H:step, 0:W:step]
    m = road[vv, uu]
    xc, yc = (uu[m] - W / 2) / f, (vv[m] - H / 2) / f
    Z = h / yc; X = xc * Z
    k = Z <= zmax
    Z, X = Z[k], X[k]
    return np.c_[gx + Z * np.sin(hd) + X * np.cos(hd), gy + Z * np.cos(hd) - X * np.sin(hd)]


def ancho_union(e, pts, cell=0.25, win=10.0, nbin=8):
    """Une las fotos en el marco de la estación (a lo largo/transversal) y mide el ancho de la corrida transversal que contiene el eje, por sub-ventana."""
    d = pts - np.array([e["x"], e["y"]])
    a = d @ np.array([e["ux"], e["uy"]]); c = d @ np.array([-e["uy"], e["ux"]])
    k = abs(a) <= win
    a, c = a[k], c[k]
    nc = int(80 / cell)
    ws = []
    for b in range(nbin):
        sel = (a >= -win + b * 2 * win / nbin) & (a < -win + (b + 1) * 2 * win / nbin)
        occ = np.zeros(nc, bool)
        ci = ((c[sel] + 40) / cell).astype(int)
        occ[ci[(ci >= 0) & (ci < nc)]] = True
        occ = np.convolve(occ, np.ones(5), "same") > 0  # cierra huecos ≤ ~1 m (marcas, muestreo)
        i0 = nc // 2
        j = np.flatnonzero(occ[i0 - 12:i0 + 12])  # eje de la calzada ±3 m
        if j.size == 0:
            continue
        i = i0 - 12 + j[len(j) // 2]
        l = i
        while l > 0 and occ[l - 1]: l -= 1
        r = i
        while r < nc - 1 and occ[r + 1]: r += 1
        ws.append((r - l + 1) * cell - 4 * cell)  # quita el engrosado del cierre
    if len(ws) < 3:
        return None
    ws = np.array(ws)
    return float(np.median(ws)), float(np.percentile(ws, 10)), float(np.percentile(ws, 90)), len(ws)


def ancho_imagen(road, h):
    H, W = road.shape
    ys, ws = [], []
    for y in range(int(.50 * H), int(.88 * H)):
        xs = np.flatnonzero(road[y])
        if xs.size < 8:
            continue
        runs = np.split(xs, np.flatnonzero(np.diff(xs) > 6) + 1)
        r = max(runs, key=len)
        if r[0] <= 2 or r[-1] >= W - 3:  # borde de imagen: ancho truncado, no medible en esa fila
            continue
        ys.append(y); ws.append(r[-1] - r[0])
    if len(ys) < 25:
        return None
    ys, ws = np.array(ys, float), np.array(ws, float)
    ok = np.ones(len(ys), bool)
    for _ in range(3):
        k, b = np.polyfit(ys[ok], ws[ok], 1)
        res = ws - (k * ys + b)
        ok = abs(res) < max(2 * res[ok].std(), 6)
    r2 = 1 - res[ok].var() / ws[ok].var()
    if k <= 0:
        return None
    return h * k, float(r2), int(ok.sum())


def referencia(est, bordes):
    """Ancho de referencia (INEGI 2010, borde izq/der 'fiable' de la misma calzada) en la estación: corte perpendicular, mediana de 5 cortes."""
    via = int(est["s"].split(":")[0])
    B = {l: [g for g in bordes.get((via, l), [])] for l in ("izq", "der")}
    nx, ny = -est["uy"], est["ux"]
    ws = []
    for o in (-10, -5, 0, 5, 10):
        cx, cy = est["x"] + o * est["ux"], est["y"] + o * est["uy"]
        corte = LineString([(cx - 25 * nx, cy - 25 * ny), (cx + 25 * nx, cy + 25 * ny)])
        t = {}
        for lado, gs in B.items():
            pts = []
            for g in gs:
                i = corte.intersection(g)
                pts += [q for q in getattr(i, "geoms", [i]) if q.geom_type == "Point"]
            if pts:
                t[lado] = [corte.project(q) for q in pts]
        if len(t) == 2:
            ws.append(min(abs(a - b) for a in t["izq"] for b in t["der"]))
    return float(np.median(ws)) if len(ws) >= 3 else None


def exportar(slug, ests, filas, h):
    """GeoJSON del contrato común: un Feature por tramo de 50 m (calzada), WGS84."""
    U2L = Transformer.from_crs(32612, 4326, always_xy=True)
    feats = []
    for e, r in zip(ests, filas):
        if not r["anchos"]:
            continue
        a = np.array(r["anchos"])
        # banda: dispersión entre fotos y prior de altura de cámara 1.35-1.75 m (h=1.5 supuesto)
        lo, hi = r["ancho_p10"] * 1.35 / h, r["ancho_p90"] * 1.75 / h
        conf = float(np.clip(0.15 * len(r["fotos"]) + 0.05 * r["subventanas"] - (r["ancho_p90"] - r["ancho_p10"]) / 20, 0, 0.8))
        ln = LineString([U2L.transform(e["x"] - 25 * e["ux"], e["y"] - 25 * e["uy"]), U2L.transform(e["x"] + 25 * e["ux"], e["y"] + 25 * e["uy"])])
        feats.append({"type": "Feature", "geometry": ln.__geo_interface__, "properties": {
            "ancho_m": round(float(np.median(a)), 2), "ancho_min_m": round(float(lo), 2), "ancho_max_m": round(float(hi), 2),
            "fecha_mas_reciente": max(r["fechas"]), "n_fotos": len(r["fotos"]), "metodo": "imagen",
            "confianza": round(conf, 2), "material": "desconocido", "sentido": r["sen"], "estacion": r["s"]}})
    os.makedirs("data/resultados/mapillary", exist_ok=True)
    json.dump({"type": "FeatureCollection", "features": feats}, open(f"data/resultados/mapillary/{slug}.geojson", "w"))


if __name__ == "__main__":
    slug, motor = sys.argv[1], sys.argv[2]
    h = float(sys.argv[3]) if len(sys.argv) > 3 else 1.5
    ests = json.load(open(f"{D}/meta_{slug}.json"))
    v = json.load(open(motor))["vialidades"][0]
    bordes = {}
    for f in v["bordes_imagen"]["features"]:
        pr = f["properties"]
        if pr["estado"] in ESTADOS:
            bordes.setdefault((pr["via_id"], pr["lado"]), []).append(transform(L2U.transform, shape(f["geometry"])))
    t0 = time.time()
    out = []
    os.makedirs(f"{D}/{slug}", exist_ok=True)
    for e in ests:
        row = {"s": e["s"], "sen": e["sen"], "n_cand": len(e["imgs"]), "fotos": [], "ref_m": referencia(e, bordes)}
        P, fechas = [], []
        for c in elegir(e):
            im = c[1]
            try:
                road = mascara(im["id"])
                g = L2U.transform(*im["computed_geometry"]["coordinates"])
                P.append(puntos_suelo(road, im["camera_parameters"][0], h, g[0], g[1], np.radians(im["computed_compass_angle"])))
                row["fotos"].append(im["id"])
                fechas.append(__import__("datetime").datetime.utcfromtimestamp(int(im["captured_at"]) / 1000).strftime("%Y-%m-%d"))
            except Exception as ex:  # noqa
                row["error"] = str(ex)[:80]
        row["fechas"] = fechas
        r = ancho_union(e, np.vstack(P)) if P else None
        if r:
            row.update(anchos=[round(r[0], 2)], ancho_p10=round(r[1], 2), ancho_p90=round(r[2], 2), subventanas=r[3], r2=[0.8])
        else:
            row.update(anchos=[], r2=[])
        out.append(row)
        if len(out) % 20 == 0:
            print(len(out), "de", len(ests), f"{time.time()-t0:.0f}s", flush=True)
    exportar(slug, ests, out, h)
    json.dump({"h_cam_m": h, "filas": out, "seg": time.time() - t0, "ram_gb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6},
              open(f"{D}/res_{slug}.json", "w"))
    print("listo", f"{time.time()-t0:.0f}s", "RAM GB", round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6, 1))
