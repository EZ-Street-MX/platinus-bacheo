"""Validación de la máscara local (SegFormer Cityscapes) vs la de Mapillary en fotos 2023+ (morelos/perif, con detecciones en caché).
Mide IoU de calzada por foto y el sesgo de ancho_union por estación (misma altura de cámara = efecto solo de máscara; y h propia de cada fuente).
Uso (raíz): SEGLOC_MODELO=b2 python scripts/validar_segloc.py [n_estaciones] -> data/resultados/segloc_validacion_<modelo>.json"""
# ruff: noqa: E501, E741
import json
import os
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
os.chdir(RAIZ)
sys.path[:0] = [str(RAIZ), str(RAIZ / "scripts" / "poc")]
os.environ.setdefault("MLY", "")
import calle_medir as cm  # noqa: E402
import calle_segloc as sl  # noqa: E402
import numpy as np  # noqa: E402
import requests  # noqa: E402

VAL = RAIZ / "data" / "mapillary" / "_val2048"
CACHE = RAIZ / "data" / "mapillary" / "_segloc" / sl.VAR


def bajar(im):
    p = VAL / f"{im['id']}.jpg"
    if not p.exists() or p.stat().st_size < 1000:
        VAL.mkdir(parents=True, exist_ok=True)
        p.write_bytes(requests.get(im["thumb_2048_url"], timeout=60).content)
    return p


def altura(procs, imgs):
    hs = {}
    for i, r in procs.items():
        hs.setdefault(imgs[i]["sequence"], []).extend(cm.h_imagen(r))
    gl = [x for v in hs.values() for x in v]
    hg = float(np.median(gl)) if len(gl) >= 10 else 1.5
    hq = {s: float(np.median(v)) if len(v) >= 5 and 1.0 <= np.median(v) <= 2.2 else hg for s, v in hs.items()}
    propia = {s for s, v in hs.items() if len(v) >= 5 and 1.0 <= np.median(v) <= 2.2}
    return hq, hg, len(gl), propia


def anchos(ests, sel, procs, imgs, hq):
    out = {}
    for e, s in zip(ests, sel, strict=False):
        P, I = [], []
        for c in s:
            im = c[1]
            r = procs[im["id"]]
            g = cm.L2U.transform(*im["computed_geometry"]["coordinates"])
            hd = np.radians(im["computed_compass_angle"])
            h = hq[im["sequence"]]
            for dst, k in ((P, "road"), (I, "isla")):
                try:
                    dst.append(cm.puntos(r[k], r, h, g[0], g[1], hd))
                except ValueError:
                    dst.append(np.empty((0, 2)))
        res = cm.ancho_union(e, np.vstack(P), np.vstack(I)) if P else None
        out[e["s"]] = res["w"] if res else None
    return out


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    ests = []
    for s in ("morelos", "perif"):
        ests += json.load(open(RAIZ / f"data/recientes/calle/meta_{s}.json"))
    cand = []
    for e in ests:
        sel = cm.elegir(e)
        if len(sel) >= 3 and all(os.path.exists(f"{cm.D}/det/{c[1]['id']}.json") for c in sel) and \
                all(cm.det_cache(c[1]["id"]) for c in sel):
            cand.append((e, sel))
    random.Random(7).shuffle(cand)
    cand = cand[:n]
    ests = [c[0] for c in cand]
    sel = [c[1] for c in cand]
    imgs = {c[1]["id"]: c[1] for s in sel for c in s}
    print("estaciones", len(ests), "fotos", len(imgs), flush=True)
    with ThreadPoolExecutor(8) as ex:
        rutas = dict(zip(imgs, ex.map(bajar, imgs.values()), strict=False))
    pm = {i: cm.procesar_imagen(im) for i, im in imgs.items()}
    t0 = time.time()
    pl = {}
    for k, (i, im) in enumerate(imgs.items()):
        pl[i] = sl.procesar_local(im, str(rutas[i]), str(CACHE))
        if k % 10 == 0:
            print(k, f"{time.time()-t0:.0f}s", flush=True)
    seg_s = (time.time() - t0) / len(imgs)
    iou, iou_flat = [], []
    for i in imgs:
        a, b = pm[i]["road"], pl[i]["road"]
        if a.shape != b.shape:
            continue
        iou.append(float((a & b).sum() / max((a | b).sum(), 1)))
        a, b = pm[i]["flat"], pl[i]["flat"]
        iou_flat.append(float((a & b).sum() / max((a | b).sum(), 1)))
    hq_m, hg_m, nc_m, prop_m = altura(pm, imgs)
    hq_l, hg_l, nc_l, prop_l = altura(pl, imgs)
    w_m = anchos(ests, sel, pm, imgs, hq_m)
    w_ml = anchos(ests, sel, pl, imgs, hq_m)  # máscara local con la misma altura (aísla el efecto de la máscara)
    w_l = anchos(ests, sel, pl, imgs, hq_l)  # máscara y altura locales
    ok = {e["s"] for e, c in zip(ests, sel, strict=False) if c and all(x[1]["sequence"] in prop_m for x in c)}  # h calibrada por autos (Mapillary)
    ok_l = {e["s"] for e, c in zip(ests, sel, strict=False) if c and all(x[1]["sequence"] in prop_m & prop_l for x in c)}

    def comp(a, b, sub=None):
        d = [b[s] - a[s] for s in a if a[s] is not None and b[s] is not None and (sub is None or s in sub)]
        return {"n": len(d), "sesgo_m": float(np.mean(d)) if d else None, "mediana_m": float(np.median(d)) if d else None,
                "mae_m": float(np.mean(np.abs(d))) if d else None, "p90_abs_m": float(np.percentile(np.abs(d), 90)) if d else None,
                "w_mediana_ref_m": float(np.median([a[s] for s in a if s in a and a[s] is not None and (sub is None or s in sub)])) if d else None}
    res = {"modelo": sl.VAR, "estaciones": len(ests), "fotos": len(imgs), "s_por_foto": seg_s,
           "iou_road_mediana": float(np.median(iou)), "iou_road_p10": float(np.percentile(iou, 10)),
           "iou_flat_mediana": float(np.median(iou_flat)),
           "autos_mapillary": nc_m, "autos_local": nc_l, "h_global_mapillary": hg_m, "h_global_local": hg_l,
           "ancho_misma_h": comp(w_m, w_ml), "ancho_h_propia": comp(w_m, w_l),
           "ancho_misma_h_solo_h_calibrada": comp(w_m, w_ml, ok), "ancho_h_propia_solo_calibrada": comp(w_m, w_l, ok_l),
           "h_secuencias_mapillary": {k: round(v, 2) for k, v in hq_m.items() if k in prop_m},
           "h_secuencias_local": {k: round(v, 2) for k, v in hq_l.items() if k in prop_l},
           "estaciones_ancho_mapillary": sum(v is not None for v in w_m.values()),
           "detalle": {s: [w_m[s], w_ml[s], w_l[s]] for s in w_m}}
    p = RAIZ / "data" / "resultados" / f"segloc_validacion_{sl.VAR}.json"
    p.write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "detalle"}, indent=1))


if __name__ == "__main__":
    main()
