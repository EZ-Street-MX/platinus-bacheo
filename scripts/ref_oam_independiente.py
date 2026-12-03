"""Referencia de calzada INDEPENDIENTE del segmentador clásico en la huella OAM (6.5 cm, 2020-01-17, CC-BY).

Dos métodos sin el clasificador por color/Otsu de `platinus.segmentacion`:
  A) UperNet-Swin OpenEarthMap (clase 3 = road), ventana deslizante a 0.30 m.
  B) SAM2.1-tiny con caja + punto positivo sobre el eje OSM y negativos en huellas de edificios OSM.
Acuerdo A y B = calzada_segura; desacuerdo (A xor B) = dudosa; resto válido = no_calzada.
Salida GeoJSON EPSG:4326.

Uso: python -m scripts.ref_oam_independiente [--cache DIR] [--salida GEOJSON]  (pesos: HF_HOME=models/hf)
Comparte con el motor: solo el eje OSM (prompt de SAM) y las huellas OSM (negativos);
NO comparte segmentación ni umbrales.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

GSD_M = 0.30
CLASES = {0: "no_calzada", 1: "dudosa", 2: "calzada_segura"}
UPERNET_ROAD = 3
BBOX_4326 = (-110.956421, 29.03546, -110.950241, 29.040262)  # huella OAM (json de la escena)


def fusionar(
    via_a: np.ndarray, via_b: np.ndarray, valido: np.ndarray, min_m2: float = 6.0, gsd: float = GSD_M
) -> np.ndarray:
    """Clases 0 no_calzada, 1 dudosa, 2 calzada_segura sobre píxeles válidos; 255 fuera de la imagen.

    Acuerdo = A y B; desacuerdo = uno solo. Se descartan manchas conexas < `min_m2` (ruido de borde)."""
    from scipy import ndimage as ndi

    out = np.full(via_a.shape, 255, np.uint8)
    out[valido] = 0
    out[valido & (via_a ^ via_b)] = 1
    out[valido & via_a & via_b] = 2
    for k in (1, 2):
        lab, n = ndi.label(out == k)
        if n:
            area = ndi.sum(np.ones_like(lab), lab, index=np.arange(1, n + 1)) * gsd * gsd
            chicas = np.isin(lab, 1 + np.flatnonzero(area < min_m2))
            out[chicas] = 0
    return out


def a_geojson(clases: np.ndarray, transform, crs="EPSG:32612", simplificar_m: float = 0.9) -> dict:
    """Vectoriza el raster de clases (0/1/2, 255 = fuera) a FeatureCollection 4326 con propiedad `clase`."""
    from rasterio.features import shapes
    from rasterio.warp import transform_geom
    from shapely.geometry import mapping, shape

    feats = []
    for geom, val in shapes(clases, mask=clases != 255, transform=transform):
        g = shape(geom).simplify(simplificar_m)
        if g.is_empty:
            continue
        g4 = transform_geom(crs, "EPSG:4326", mapping(g), precision=6)
        feats.append(
            {
                "type": "Feature",
                "properties": {"clase": CLASES[int(val)], "area_m2": round(g.area, 1)},
                "geometry": g4,
            }
        )
    return {"type": "FeatureCollection", "features": feats}


# ---------------------------------------------------------------- insumos y métodos (pesados, perezosos)
def cargar_rgb(tif: Path, gsd: float = GSD_M):
    import rasterio
    from rasterio.transform import from_origin
    from rasterio.warp import Resampling, reproject, transform_bounds

    x0, y0, x1, y1 = transform_bounds("EPSG:4326", "EPSG:32612", *BBOX_4326)
    w, h = int((x1 - x0) / gsd), int((y1 - y0) / gsd)
    tr = from_origin(x0, y1, gsd, gsd)
    a = np.zeros((3, h, w), np.uint8)
    with rasterio.open(tif) as r:
        for b in range(3):
            reproject(
                rasterio.band(r, b + 1),
                a[b],
                dst_transform=tr,
                dst_crs="EPSG:32612",
                resampling=Resampling.average,
            )
    return np.moveaxis(a, 0, -1), tr


def upernet_via(rgb: np.ndarray, pesos: Path, tile: int = 640, solape: int = 64) -> np.ndarray:
    import torch
    from transformers import UperNetForSemanticSegmentation

    mod = UperNetForSemanticSegmentation.from_pretrained(str(pesos)).eval()
    mean, std = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)
    h, w = rgb.shape[:2]
    prob = np.zeros((h, w), np.float32)
    n = np.zeros((h, w), np.float32)
    for y in range(0, h, tile - solape):
        for x in range(0, w, tile - solape):
            y1, x1 = min(y + tile, h), min(x + tile, w)
            y0, x0 = max(0, y1 - tile), max(0, x1 - tile)
            c = rgb[y0:y1, x0:x1]
            if (c == 0).all(-1).mean() > 0.95:
                continue
            xt = torch.from_numpy(((c.astype(np.float32) / 255 - mean) / std).transpose(2, 0, 1))[None]
            with torch.no_grad():
                lg = mod(pixel_values=xt).logits
            lg = torch.nn.functional.interpolate(lg, size=c.shape[:2], mode="bilinear").softmax(1)[0]
            prob[y0:y1, x0:x1] += lg[UPERNET_ROAD].numpy()
            n[y0:y1, x0:x1] += 1
    return prob / np.maximum(n, 1) >= 0.5  # aprox. del argmax: clase vía dominante >= 0.5


def sam_via(
    rgb, puntos_px, edificios_px, repo="facebook/sam2.1-hiera-tiny", r_px=45, tile=512, paso=384, g=GSD_M
):
    """Votos SAM2: caja ±r_px + punto positivo por punto del eje; negativos = 6 huellas cercanas. Máscara =
    la de mayor IoU predicho (>= 0.5), >= 150 m2 y < 85 % de la caja."""
    import torch
    from transformers import Sam2Model, Sam2Processor

    m, p = Sam2Model.from_pretrained(repo).eval(), Sam2Processor.from_pretrained(repo)
    h, w = rgb.shape[:2]
    votos = np.zeros((h, w), np.uint8)
    for ty in range(0, h, paso):
        for tx in range(0, w, paso):
            ya, xa = min(ty, max(0, h - tile)), min(tx, max(0, w - tile))
            yb, xb = min(ya + tile, h), min(xa + tile, w)
            crop = rgb[ya:yb, xa:xb]
            if (crop == 0).all(-1).mean() > 0.6:
                continue
            sel = (puntos_px[:, 0] >= xa + 40) & (puntos_px[:, 0] < xb - 40)
            sel &= (puntos_px[:, 1] >= ya + 40) & (puntos_px[:, 1] < yb - 40)
            P = puntos_px[sel] - [xa, ya]
            P = P[~(crop[P[:, 1].astype(int), P[:, 0].astype(int)] == 0).all(-1)] if len(P) else P
            if not len(P):
                continue
            B = edificios_px[
                (edificios_px[:, 0] >= xa)
                & (edificios_px[:, 0] < xb)
                & (edificios_px[:, 1] >= ya)
                & (edificios_px[:, 1] < yb)
            ] - [xa, ya]
            G = []
            for q in P:
                pp = [(q[0], q[1], 1)]
                if len(B):
                    pp += [(B[i][0], B[i][1], 0) for i in np.argsort(np.hypot(*(B - q).T))[:6]]
                else:
                    pp += [(q[0] + 1, q[1] + 1, 1)]
                G.append((pp + [pp[-1]] * 7)[:7])
            with torch.no_grad():
                emb = m.get_image_embeddings(p(images=crop, return_tensors="pt")["pixel_values"])
                for i in range(0, len(G), 16):
                    gg = G[i : i + 16]
                    ii = p(
                        images=crop,
                        input_boxes=[
                            [[q[0][0] - r_px, q[0][1] - r_px, q[0][0] + r_px, q[0][1] + r_px] for q in gg]
                        ],
                        input_points=[[[[z[0], z[1]] for z in q] for q in gg]],
                        input_labels=[[[z[2] for z in q] for q in gg]],
                        return_tensors="pt",
                    )
                    o = m(
                        image_embeddings=emb,
                        input_boxes=ii["input_boxes"],
                        input_points=ii["input_points"],
                        input_labels=ii["input_labels"],
                        multimask_output=True,
                    )
                    mk = p.post_process_masks(o.pred_masks, ii["original_sizes"], binarize=True)[0].numpy()
                    for k, io in zip(mk, o.iou_scores[0].numpy(), strict=True):
                        ar = k.sum((1, 2))
                        c = [
                            (io[j], j)
                            for j in range(3)
                            if ar[j] * g * g >= 150 and ar[j] <= 0.85 * (2 * r_px) ** 2 and io[j] >= 0.5
                        ]
                        if c:
                            votos[ya:yb, xa:xb] += k[max(c)[1]].astype(np.uint8)
    return votos >= 1


def construir(tif: Path, pesos_upernet: Path, cache: Path) -> tuple[np.ndarray, object]:
    from shapely.geometry import box

    from platinus import vision_banco as vb
    from scripts import banco_comun as bc

    rgb, tr = cargar_rgb(tif)
    h, w = rgb.shape[:2]
    cache.mkdir(parents=True, exist_ok=True)
    f_u, f_s = cache / "upernet_via.npy", cache / "sam_via.npy"
    if not f_u.exists():
        np.save(f_u, upernet_via(rgb, pesos_upernet))
    if not f_s.exists():
        bb = (tr.c, tr.f - h * GSD_M, tr.c + w * GSD_M, tr.f)
        px = lambda xs, ys: np.stack([(np.asarray(xs) - tr.c) / GSD_M, (tr.f - np.asarray(ys)) / GSD_M], 1)  # noqa: E731
        pts = [ln.interpolate(d) for ln in vb._vias(bb, None, None) for d in np.arange(0, ln.length, 12.0)]
        geos, arbol = bc._edificios()
        ed = [
            geos[i].buffer(-1.5).representative_point()
            for i in arbol.query(box(*bb))
            if not geos[i].buffer(-1.5).is_empty
        ]
        dentro = lambda a: a[(a[:, 0] >= 0) & (a[:, 0] < w) & (a[:, 1] >= 0) & (a[:, 1] < h)]  # noqa: E731
        ppx = dentro(px([q.x for q in pts], [q.y for q in pts]))
        bpx = dentro(px([q.x for q in ed], [q.y for q in ed])) if ed else np.zeros((0, 2))
        np.save(f_s, sam_via(rgb, ppx, bpx))
    a, b = np.load(f_u), np.load(f_s)
    return fusionar(a, b, ~(rgb == 0).all(-1)), tr


def main(argv=None) -> int:
    from platinus import config

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    d = Path(config.DATA_DIR)
    p.add_argument(
        "--tif", type=Path, default=next(iter(sorted((d / "oam_cmp" / "ortofotos").glob("*.tif"))), None)
    )
    p.add_argument(
        "--pesos", type=Path, default=Path("models/oss/hf_upernet-swin-openearthmap-road-segmentation")
    )
    p.add_argument("--cache", type=Path, default=d / "oam_cmp" / "ref_indep")
    p.add_argument("--salida", type=Path, default=Path("docs/evaluacion/banco/ref_oam_independiente.geojson"))
    a = p.parse_args(argv)
    clases, tr = construir(a.tif, a.pesos, a.cache)
    fc = a_geojson(clases, tr)
    fc["properties"] = {
        "fuente": "OpenAerialMap tirogue 2020-01-17 6.5 cm CC-BY-4.0 (remuestreo 0.30 m)",
        "metodos": "UperNet-Swin OpenEarthMap (clase road) AND SAM2.1-tiny (eje OSM + negativos huellas OSM)",
        "nota": "NO es verdad de campo: referencia independiente del segmentador clasico, n=1 ventana",
    }
    a.salida.write_text(json.dumps(fc, separators=(",", ":")))
    for k, nom in CLASES.items():
        print(nom, round(float((clases == k).sum()) * GSD_M**2), "m2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
