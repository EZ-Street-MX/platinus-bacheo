"""PoC nivel calle: SegFormer (Cityscapes) -> máscara de calzada -> ancho por fila con plano de suelo.
Ancho(fila) = (xd-xi)*h/(y-y_horizonte), independiente de la focal. Supone cámara nivelada, h conocida (SUPUESTO).
Uso: python calle_ancho.py img.jpg [h_cam_m]"""
import resource, sys, time
import numpy as np, torch
from PIL import Image
from transformers import SegformerForSemanticSegmentation, SegformerImageProcessor

torch.set_num_threads(2)
M = "nvidia/segformer-b2-finetuned-cityscapes-1024-1024"


def ancho_por_fila(mask, h, y_hor, ymin_dist=0.12):
    """mask bool HxW (calzada) -> (distancia_adelante_rel, ancho_m) por fila bajo el horizonte; solo tramo conexo central."""
    out = []
    H, W = mask.shape
    for y in range(int(y_hor) + max(5, int(ymin_dist * H)), H):
        xs = np.flatnonzero(mask[y])
        if xs.size < 5:
            continue
        # tramo conexo que contiene la columna central inferior
        runs = np.split(xs, np.flatnonzero(np.diff(xs) > 3) + 1)
        r = max(runs, key=len)
        out.append((y, (r[-1] - r[0]) * h / (y - y_hor)))
    return out


def main(p, h=1.5):
    t0 = time.time()
    proc = SegformerImageProcessor.from_pretrained(M)
    mod = SegformerForSemanticSegmentation.from_pretrained(M).eval()
    im = Image.open(p).convert("RGB")
    im.thumbnail((1024, 1024))
    t1 = time.time()
    with torch.no_grad():
        lg = mod(**proc(images=im, return_tensors="pt", do_resize=False)).logits
    lab = torch.nn.functional.interpolate(lg, size=im.size[::-1], mode="bilinear").argmax(1)[0].numpy()
    t2 = time.time()
    road = lab == 0  # Cityscapes: 0 road, 1 sidewalk
    H = road.shape[0]
    y_hor = H / 2  # SUPUESTO: horizonte al centro
    filas = ancho_por_fila(road, h, y_hor)
    w = np.array([a for y, a in filas if 0.15 * H < y - y_hor < 0.45 * H])
    print(f"{p.split('/')[-1]} {im.size} carga {t1-t0:.1f}s infer {t2-t1:.1f}s RAM {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1e6:.1f}GB "
          f"road%={100*road.mean():.0f} ancho_m mediana={np.median(w) if w.size else float('nan'):.1f} IQR={np.percentile(w,25) if w.size else 0:.1f}-{np.percentile(w,75) if w.size else 0:.1f}")
    Image.fromarray((road * 255).astype("uint8")).resize((320, int(320 * H / road.shape[1]))).save(p.replace(".jpg", "_road.png"))


if __name__ == "__main__":
    if sys.argv[1] == "--sint":  # verificación de la fórmula con render sintético (NO es medición real)
        H, W, f, h, A = 600, 800, 500, 1.5, 7.0
        yy, xx = np.mgrid[0:H, 0:W]
        d = np.where(yy > H / 2, f * h / np.maximum(yy - H / 2, 1e-6), np.inf)
        m = np.abs((xx - W / 2) * d / f) < A / 2
        w = [a for y, a in ancho_por_fila(m, h, H / 2)]
        print("sintético: ancho real", A, "estimado", round(float(np.median(w)), 2))
    else:
        main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 1.5)
