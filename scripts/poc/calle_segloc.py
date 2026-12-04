"""Segmentación local de calzada (CPU) para fotos sin segmentación Mapillary (<2019). Alternativa opt-in (flag), no cambia el método v2.
Modelo: SegFormer-B5 Cityscapes (NVIDIA, licencia NC/educativa de SegFormer; Xie et al. 2021), pesos en models/segformer-b5-cityscapes/
(descarga: scripts/poc/calle_segloc.py --descargar). Salida compatible con calle_medir.procesar_imagen (road, flat, isla, cars)."""
import os, sys, time
import numpy as np
from PIL import Image

VAR = os.environ.get("SEGLOC_MODELO", "b5")  # b5 (84M) | b2 (27M)
MODELO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "models", f"segformer-{VAR}-cityscapes")
URL = f"https://huggingface.co/nvidia/segformer-{VAR}-finetuned-cityscapes-1024-1024/resolve/main/"
W0 = 1024
C_ROAD, C_SIDEWALK, C_SKY = 0, 1, 10
C_VEH = (13, 14, 15, 16, 17, 18)  # car, truck, bus, train, motorcycle, bicycle (Mapillary los suma a 'road')
_M = {}


def descargar():
    import requests
    os.makedirs(MODELO, exist_ok=True)
    for f in ("config.json", "preprocessor_config.json", "pytorch_model.bin"):
        p = os.path.join(MODELO, f)
        if not os.path.exists(p):
            open(p, "wb").write(requests.get(URL + f, timeout=900).content)


def _modelo():
    if "m" not in _M:
        import torch
        from transformers import SegformerForSemanticSegmentation
        torch.set_num_threads(int(os.environ.get("SEGLOC_THREADS", "4")))
        if not os.path.exists(os.path.join(MODELO, "pytorch_model.bin")):
            descargar()
        _M["m"] = SegformerForSemanticSegmentation.from_pretrained(MODELO).eval()
    return _M["m"]


def clases(ruta, cache=None):
    """Mapa de clases Cityscapes (uint8, ancho 1024) de una foto; cache opcional en PNG."""
    if cache and os.path.exists(cache):
        return np.array(Image.open(cache))
    import torch
    im = Image.open(ruta).convert("RGB")
    W, H = W0, int(W0 * im.height / im.width)  # mismo tamaño que calle_medir.procesar_imagen
    a = (np.asarray(im.resize((W, H), Image.BILINEAR), dtype=np.float32) / 255 - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]
    x = torch.from_numpy(a.transpose(2, 0, 1)[None].astype(np.float32))
    with torch.inference_mode():
        lg = _modelo()(pixel_values=x).logits
        lg = torch.nn.functional.interpolate(lg, scale_factor=2, mode="bilinear", align_corners=False)  # 1/2 res; luego vecino más cercano
    c = lg.argmax(1)[0].numpy().astype(np.uint8)
    c = np.asarray(Image.fromarray(c).resize((W, H), Image.NEAREST))
    if cache:
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        Image.fromarray(c).save(cache)
    return c


def mascaras(c):
    """Clases -> dict(road, flat, isla, cars[(w_px, y_base, aspecto)]) como procesar_imagen (road = calzada + vehículos)."""
    import cv2
    veh = np.isin(c, C_VEH)
    flat = c == C_ROAD
    cars = []
    n, lab, st, _ = cv2.connectedComponentsWithStats(((c == 13)).astype(np.uint8), connectivity=8)
    W = c.shape[1]
    for i in range(1, n):
        x, y, w, h, area = st[i]
        if x > 3 and x + w < W - 3 and w > 14 and h > 0 and area > 0.5 * w * h:
            cars.append((float(w), float(y + h), w / h))
    return {"road": flat | veh, "flat": flat, "isla": c == C_SIDEWALK, "cars": cars}


def procesar_local(im, ruta, cache_dir=None):
    """Equivalente a calle_medir.procesar_imagen con la máscara local (sin luminancia). Altura/pitch/f vienen de los metadatos, no se inventan."""
    import calle_medir as cm
    W = W0
    c = clases(ruta, os.path.join(cache_dir, f"{im['id']}.png") if cache_dir else None)
    r = mascaras(c)
    r.update(pitch=cm.pitch_deg(im), f=im["camera_parameters"][0] * max(c.shape), H=c.shape[0], lum=None)
    return r


if __name__ == "__main__":
    if "--descargar" in sys.argv:
        descargar()
    for p in sys.argv[1:]:
        if p.startswith("--"):
            continue
        t = time.time()
        c = clases(p)
        print(p, c.shape, f"{time.time()-t:.1f}s", "road%", round(100 * (c == 0).mean(), 1))
