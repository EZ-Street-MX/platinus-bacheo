"""PoC 3D Mapillary, etapa 1: SfM (sfm_cluster) -> plano de suelo por imagen -> selección -> miniatura -> SegFormer.
Token solo de env MLY. Uso: mly3d_prep.py <slug> <max_tramos> [tramo_inicial]
Salida: data/recientes/mly3d/<slug>/{sfm/*.json, seg/<id>.npz (label uint8, pose, plano), sel.json}"""
import json, os, sys, time, resource, urllib.request, zlib
from pathlib import Path
import numpy as np, pyproj
from shapely.geometry import LineString, Point
from shapely.ops import linemerge, unary_union
from platinus import corridor
NOMBRES = {"periferico_sur": "Periférico Sur", "bulevar_jose_maria_morelos": "Bulevar José María Morelos"}
TR = 50.0
T2U = pyproj.Transformer.from_crs(4326, 32612, always_xy=True)

def eje_via(nombre):
    c = corridor.identificar(nombre)
    ls = [v.linea for v in c.vias if v.linea is not None and not v.es_enlace]
    m = linemerge(unary_union(ls))
    if m.geom_type == "MultiLineString":
        m = max(m.geoms, key=lambda g: g.length)
    return m

def aa2R(w):
    th = np.linalg.norm(w)
    if th < 1e-12: return np.eye(3)
    k = w / th; K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + np.sin(th) * K + (1 - np.cos(th)) * K @ K


import cv2
DBG = bool(os.environ.get('DBG'))
def undist(x, y, k1, k2):
    xu, yu = x.copy(), y.copy()
    for _ in range(5):
        r2 = xu ** 2 + yu ** 2; f = 1 + k1 * r2 + k2 * r2 ** 2; xu, yu = x / f, y / f
    return xu, yu

def pose(s):
    R = aa2R(np.array(s["rotation"])); t = np.array(s["translation"]); return R, t, -R.T @ t

def norm_pts(kp, w, h, cam):
    m = max(w, h); x = (kp[:, 0] - w / 2) / m / cam["focal"]; y = (kp[:, 1] - h / 2) / m / cam["focal"]
    return undist(x, y, cam.get("k1", 0), cam.get("k2", 0))

def tri_par(imA, imB, sA, sB, cam, lab):
    """Triangula SIFT de la calzada (máscara road) entre dos tomas con poses SfM (escala métrica) y ajusta el plano de suelo.
    -> (n, c, ninl, nmatch) con n·x=c (mundo ENU), o None"""
    sift = cv2.SIFT_create(4000)
    h, w = imA.shape[:2]
    mk = np.zeros((h, w), np.uint8); mk[(lab == 0)] = 255; mk[: int(h * 0.5)] = 0
    ga, gb = cv2.cvtColor(imA, cv2.COLOR_RGB2GRAY), cv2.cvtColor(imB, cv2.COLOR_RGB2GRAY)
    ka, da = sift.detectAndCompute(ga, mk); kb, db = sift.detectAndCompute(gb, None)
    if da is None or db is None or len(ka) < 30: return None
    m = cv2.BFMatcher().knnMatch(da, db, k=2)
    m = [a for a, b in (x for x in m if len(x) == 2) if a.distance < 0.75 * b.distance]
    DBG and print('kp',len(ka),len(kb),'match',len(m))
    if len(m) < 6: return None
    pa = np.float32([ka[a.queryIdx].pt for a in m]); pb = np.float32([kb[a.trainIdx].pt for a in m])
    xa, ya = norm_pts(pa, w, h, cam); xb, yb = norm_pts(pb, w, h, cam)
    Ra, ta, Ca = pose(sA); Rb, tb, Cb = pose(sB)
    # restricción epipolar con poses conocidas
    Rr = Rb @ Ra.T; tr = tb - Rr @ ta; tx = np.array([[0, -tr[2], tr[1]], [tr[2], 0, -tr[0]], [-tr[1], tr[0], 0]]); Em = tx @ Rr
    xa3 = np.stack([xa, ya, np.ones_like(xa)], 1); xb3 = np.stack([xb, yb, np.ones_like(xb)], 1)
    err = np.abs(np.einsum("ij,jk,ik->i", xb3, Em, xa3)) / np.linalg.norm((Em @ xa3.T).T[:, :2], axis=1)
    ok = err < 3.0 / (max(w, h) * cam["focal"])
    DBG and print('epi ok',ok.sum(),np.median(err)*max(w,h)*cam['focal'])
    if ok.sum() < 5: return None
    X = cv2.triangulatePoints(np.hstack([Ra, ta[:, None]]), np.hstack([Rb, tb[:, None]]), np.stack([xa, ya])[:, ok], np.stack([xb, yb])[:, ok])
    X = (X[:3] / X[3]).T
    d = (X - Ca) @ Ra[2]; dist = np.linalg.norm(X - Ca, axis=1)
    X = X[(d > 2) & (dist < 28)]
    return X

def plano_pool(Xs):
    X = np.vstack(Xs)
    if len(X) < 15: return None
    rng = np.random.default_rng(0); best = (0, None)
    for _ in range(400):
        a, b, c3 = X[rng.choice(len(X), 3, replace=False)]
        n = np.cross(b - a, c3 - a); nn = np.linalg.norm(n)
        if nn < 1e-9: continue
        n /= nn
        if n[2] < 0: n = -n
        if n[2] < 0.9: continue
        k = (np.abs((X - a) @ n) < 0.07).sum()
        if k > best[0]: best = (k, (a, n))
    if best[1] is None or best[0] < 12: return None
    a, n = best[1]; inl = np.abs((X - a) @ n) < 0.07; Xi = X[inl]; mu = Xi.mean(0)
    n = np.linalg.svd(Xi - mu)[2][2]
    if n[2] < 0: n = -n
    return n, float(n @ mu), int(inl.sum()), len(X)

def descarga(url, dest, zl=False):
    if dest.exists(): return
    b = urllib.request.urlopen(url, timeout=90).read()
    dest.write_bytes(zlib.decompress(b) if zl else b)

def plano(P, C):
    """RANSAC plano de suelo (z arriba) con puntos SfM cercanos bajo la cámara. -> (n, c, ninl) con n·x=c, o None"""
    d = P - C; h = np.hypot(d[:, 0], d[:, 1]); dz = C[2] - P[:, 2]
    Q = P[(h < 35) & (dz > 0.8) & (dz < 3.5)]
    if len(Q) < 25: return None
    rng = np.random.default_rng(0); best = (0, None)
    for _ in range(400):
        a, b, c3 = Q[rng.choice(len(Q), 3, replace=False)]
        n = np.cross(b - a, c3 - a); nn = np.linalg.norm(n)
        if nn < 1e-9: continue
        n /= nn
        if n[2] < 0: n = -n
        if n[2] < 0.97: continue
        inl = np.abs((Q - a) @ n) < 0.08
        if inl.sum() > best[0]: best = (inl.sum(), inl)
    if best[1] is None or best[0] < 25: return None
    X = Q[best[1]]; mu = X.mean(0); n = np.linalg.svd(X - mu)[2][2]
    if n[2] < 0: n = -n
    return n, float(n @ mu), int(best[0])

def main(slug, maxt, t0=0):
    base = Path("data/recientes/mly3d") / slug
    for s in ("sfm", "seg", "thumb"): (base / s).mkdir(parents=True, exist_ok=True)
    meta = [i for i in json.load(open(f"data/recientes/mly3d/{slug}.meta.json")) if "url" in i["sfm_cluster"]]
    eje = eje_via(NOMBRES[slug]); print("eje m", round(eje.length))
    ntr = int(eje.length // TR)
    # proyección de cada imagen al eje
    for i in meta:
        x, y = T2U.transform(*i["computed_geometry"]["coordinates"]); i["xy"] = (x, y)
        i["s"] = eje.project(Point(x, y)); i["dlat"] = eje.distance(Point(x, y))
    cl = {}
    for i in meta: cl.setdefault(i["sfm_cluster"]["id"], i["sfm_cluster"]["url"])
    # selección: por tramo hasta 6 imágenes (≤14 m del eje, 1 por ~8 m de s), ve 22 m adelante o atrás
    sel = {}
    for k in range(t0, min(ntr, t0 + maxt)):
        a, b = k * TR, (k + 1) * TR
        c = sorted([i for i in meta if a - 25 <= i["s"] <= b + 25 and i["dlat"] <= 14], key=lambda i: abs(i["s"] - (a + b) / 2))
        got = []
        for i in c:
            if all(abs(i["s"] - g["s"]) >= 8 or g["sequence"] != i["sequence"] for g in got): got.append(i)
            if len(got) >= 6: break
        for g in got: sel[g["id"]] = g
    print("tramos", t0, "-", min(ntr, t0 + maxt), "imágenes", len(sel))
    # SfM clusters
    SF = {}
    for cid in {g["sfm_cluster"]["id"] for g in sel.values()}:
        p = base / "sfm" / f"{cid}.json"; descarga(cl[cid], p, True)
        SF[cid] = json.load(open(p))[0]
    import torch
    from PIL import Image
    from transformers import SegformerForSemanticSegmentation, SegformerImageProcessor
    torch.set_num_threads(2)
    M = "nvidia/segformer-b2-finetuned-cityscapes-1024-1024"
    proc = SegformerImageProcessor.from_pretrained(M); mod = SegformerForSemanticSegmentation.from_pretrained(M).eval()
    rep = {"ok": 0, "sin_sfm": 0, "sin_plano": 0, "h_inverosimil": 0, "orient": 0}; tseg = []
    for iid, g in sel.items():
        out = base / "seg" / f"{iid}.npz"
        if out.exists(): rep["ok"] += 1; continue
        r = SF[g["sfm_cluster"]["id"]]
        ref = r["reference_lla"]; E0, N0 = T2U.transform(ref["longitude"], ref["latitude"])
        sh = [s for s in r["shots"].values() if abs(float(s["capture_time"]) * 1000 - int(g["captured_at"])) < 3]
        if len(sh) != 1: rep["sin_sfm"] += 1; continue
        s = sh[0]
        if str(s["orientation"]) != "1": rep["orient"] += 1; continue
        R = aa2R(np.array(s["rotation"])); t = np.array(s["translation"]); C = -R.T @ t
        cam = r["cameras"][s["camera"]]
        try: descarga(g["thumb_2048_url"], base / "thumb" / f"{iid}.jpg")
        except Exception as e: print("thumb", iid, str(e)[:60]); continue
        im = Image.open(base / "thumb" / f"{iid}.jpg").convert("RGB"); im.thumbnail((1024, 1024))
        t1 = time.time()
        with torch.no_grad():
            lg = mod(**proc(images=im, return_tensors="pt", do_resize=False)).logits
        lab = torch.nn.functional.interpolate(lg, size=im.size[::-1], mode="bilinear").argmax(1)[0].numpy().astype(np.uint8)
        tseg.append(time.time() - t1)
        # SIN plano: la nube SfM/triangulación de textura no fija el suelo (ver docs); h_cam se calibra en mly3d_fuse
        n = np.array([0., 0., 1.]); c = float(C @ n) - 1.5; h = float("nan"); ninl = (0, 0)
        os.remove(base / "thumb" / f"{iid}.jpg")
        np.savez_compressed(out, lab=lab, R=R, C=C, n=n, c=c, h=h, ninl=ninl, E0=E0, N0=N0, f=cam["focal"], k1=cam.get("k1", 0), k2=cam.get("k2", 0),
                            s=g["s"], t=int(g["captured_at"]), seq=g["sequence"])
        rep["ok"] += 1
    json.dump({"sel": [{"id": k, "s": v["s"], "captured_at": v["captured_at"]} for k, v in sel.items()], "rep": rep,
               "seg_s_media": float(np.mean(tseg)) if tseg else None, "ram_pico_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024},
              open(base / "prep.json", "w"))
    print(rep, "seg s/img", np.mean(tseg) if tseg else None, "RAM MB", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)

if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 0)
