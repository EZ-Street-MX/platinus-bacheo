"""Entrena U-Net pequeña desde un manifiesto JSONL de ortofotos y máscaras locales."""

import argparse
import io
import json
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image, ImageFilter
from rasterio.features import rasterize
from rasterio.warp import transform_geom
from rasterio.windows import Window

from platinus.segmentacion import ASFALTO, N_CLASES
from platinus.segmentador_onnx import OEM_CLASES, entrada_rgb

# Paleta oficial de OpenEarthMap (open_earth_map/utils.py).
_PALETA_OEM = (
    (0, 0, 0),
    (128, 0, 0),
    (0, 255, 36),
    (148, 148, 148),
    (255, 255, 255),
    (34, 97, 38),
    (0, 69, 255),
    (75, 181, 73),
    (222, 31, 7),
)


def pares(manifiesto):
    filas = []
    with manifiesto.open(encoding="utf-8") as archivo:
        for linea in archivo:
            if linea.strip():
                fila = json.loads(linea)
                filas.append({k: manifiesto.parent / v for k, v in fila.items()})
    if not filas:
        raise ValueError("El manifiesto está vacío")
    return filas


def leer(par, esquema, rng=None, tam=256):
    with rasterio.open(par["rgb"]) as src:
        ventana = None
        if rng is not None:
            h, w = min(src.height, tam), min(src.width, tam)
            x = int(rng.integers(src.width - w + 1))
            y = int(rng.integers(src.height - h + 1))
            ventana = Window(x, y, w, h)
        rgb = src.read([1, 2, 3], window=ventana).transpose(1, 2, 0)
        if "geojson" in par:
            if esquema != "platinus" or src.crs is None:
                raise ValueError("GeoJSON requiere esquema platinus y ortofoto georreferenciada")
            datos = json.loads(par["geojson"].read_text(encoding="utf-8"))
            formas = [
                (transform_geom("EPSG:4326", src.crs, f["geometry"]), f["properties"]["clase"])
                for f in datos["features"]
            ]
            transform = src.window_transform(ventana) if ventana else src.transform
            mascara = rasterize(formas, out_shape=rgb.shape[:2], transform=transform, fill=0, dtype="uint8")
        else:
            with rasterio.open(par["mascara"]) as mask:
                if (mask.height, mask.width) != (src.height, src.width):
                    raise ValueError("La máscara y la ortofoto deben tener las mismas dimensiones")
                if esquema == "openearthmap" and mask.count >= 3:
                    colores = mask.read([1, 2, 3], window=ventana).transpose(1, 2, 0)
                    mascara = np.full(rgb.shape[:2], 255, dtype=np.uint8)
                    for clase, color in enumerate(_PALETA_OEM):
                        mascara[(colores == color).all(axis=-1)] = clase
                else:
                    mascara = mask.read(1, window=ventana)
    k = N_CLASES if esquema == "platinus" else len(OEM_CLASES)
    if not np.issubdtype(mascara.dtype, np.integer) or np.any((mascara < 0) | (mascara >= k)):
        raise ValueError(f"Etiquetas fuera del esquema {esquema}; se requieren IDs enteros en [0, {k - 1}]")
    return rgb, mascara.astype(np.int64)


def ruido_gaussiano(rgb, sigma, semilla=0):
    r = np.random.default_rng(semilla)
    return np.clip(rgb.astype(np.float32) + r.normal(0, sigma, rgb.shape), 0, 255).astype(np.uint8)


def desenfoque(rgb, radio):
    return np.asarray(Image.fromarray(np.ascontiguousarray(rgb)).filter(ImageFilter.GaussianBlur(radio)))


def jpeg(rgb, calidad):
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(rgb)).save(buf, "JPEG", quality=int(calidad))
    return np.asarray(Image.open(io.BytesIO(buf.getvalue())).convert("RGB"))


def cambio_gsd(rgb, factor):
    """Simula otro GSD: reduce por `factor` (>1 = más grueso) y reescala al tamaño original."""
    h, w = rgb.shape[:2]
    chico = Image.fromarray(np.ascontiguousarray(rgb)).resize(
        (max(1, round(w / factor)), max(1, round(h / factor))), Image.BILINEAR
    )
    return np.asarray(chico.resize((w, h), Image.BILINEAR))


def fotometria(rgb, rng):
    """Aumentos fotométricos sobre RGB uint8: brillo/contraste, desenfoque, ruido y JPEG calidad 30-70."""
    if rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[2] != 3:
        return rgb
    contraste, brillo = rng.uniform(0.85, 1.15), rng.uniform(-12, 12)
    rgb = np.clip((rgb.astype(np.float32) - 127.5) * contraste + 127.5 + brillo, 0, 255).astype(np.uint8)
    if rng.random() < 0.3:
        rgb = desenfoque(rgb, rng.uniform(0.3, 1.5))
    if rng.random() < 0.3:
        rgb = ruido_gaussiano(rgb, rng.uniform(1, 8), int(rng.integers(2**31)))
    if rng.random() < 0.3:
        rgb = jpeg(rgb, rng.integers(30, 71))
    return rgb


def aumentar(rgb, mascara, rng):
    giro = int(rng.integers(0, 4))
    rgb, mascara = np.rot90(rgb, giro), np.rot90(mascara, giro)
    if rng.random() < 0.5:
        rgb, mascara = rgb[:, ::-1], mascara[:, ::-1]
    rgb = fotometria(rgb, rng)
    return rgb, np.ascontiguousarray(mascara)


def peso_bordes(epoca, epocas):
    """Eleva la contribución del borde desde 20 % hasta 90 %."""
    return 0.2 + 0.7 * (epoca / max(epocas - 1, 1))


def perdida_con_bordes(logits, etiquetas, pesos, peso, radio_px):
    """Combina la pérdida global y la pérdida en la banda de transición asfalto/fondo."""
    from torch.nn import functional as f

    asfalto = (etiquetas == ASFALTO).to(logits.dtype).unsqueeze(1)
    ventana = 2 * radio_px + 1
    exterior = f.max_pool2d(asfalto, ventana, stride=1, padding=radio_px)
    interior = -f.max_pool2d(-asfalto, ventana, stride=1, padding=radio_px)
    banda = (exterior != interior).squeeze(1)
    global_ = f.cross_entropy(logits, etiquetas, weight=pesos)
    if not banda.any():
        return global_
    local = f.cross_entropy(logits.movedim(1, -1)[banda], etiquetas[banda], weight=pesos)
    return (1 - peso) * global_ + peso * local


def entrenar(args):
    import onnx
    import torch
    from torch import nn
    from torch.nn import functional as f

    class UNetMini(nn.Module):
        def __init__(self, k):
            super().__init__()
            self.encoder = nn.Sequential(nn.Conv2d(3, 12, 3, padding=1), nn.ReLU())
            self.bajo = nn.Sequential(
                nn.Conv2d(12, 24, 3, padding=1),
                nn.ReLU(),
                nn.Conv2d(24, 24, 3, dilation=2, padding=2),
                nn.ReLU(),
            )
            self.decoder = nn.Sequential(nn.Conv2d(36, 16, 3, padding=1), nn.ReLU(), nn.Conv2d(16, k, 1))

        def forward(self, imagen):
            alto = self.encoder(imagen)
            bajo = self.bajo(f.avg_pool2d(alto, 2, ceil_mode=True))
            arriba = f.interpolate(bajo, size=alto.shape[-2:], mode="nearest")
            return self.decoder(torch.cat((alto, arriba), dim=1))

    class UNetResNet18(nn.Module):
        def __init__(self, k, ruta_pesos):
            from torchvision.models import resnet18

            super().__init__()
            base = resnet18()
            base.load_state_dict(torch.load(ruta_pesos, map_location="cpu", weights_only=True))
            self.encoder = nn.Sequential(base.conv1, base.bn1, base.relu, base.maxpool, base.layer1)
            self.contexto = base.layer2
            for modulo in (self.encoder, self.contexto):
                modulo.requires_grad_(False).eval()
            self.proyeccion = nn.Conv2d(128, 32, 1)
            self.decoder = nn.Sequential(nn.Conv2d(96, 48, 3, padding=1), nn.ReLU(), nn.Conv2d(48, k, 1))
            self.register_buffer("media", torch.tensor([0.485, 0.456, 0.406]).reshape(1, 3, 1, 1))
            self.register_buffer("desviacion", torch.tensor([0.229, 0.224, 0.225]).reshape(1, 3, 1, 1))

        def forward(self, imagen):
            detalle = self.encoder((imagen - self.media) / self.desviacion)
            contexto = self.proyeccion(self.contexto(detalle))
            contexto = f.interpolate(contexto, size=detalle.shape[-2:], mode="bilinear", align_corners=False)
            logits = self.decoder(torch.cat((detalle, contexto), dim=1))
            return f.interpolate(logits, size=imagen.shape[-2:], mode="bilinear", align_corners=False)

    torch.set_num_threads(args.hilos)
    torch.manual_seed(args.semilla)
    rng = np.random.default_rng(args.semilla)
    k = N_CLASES if args.esquema == "platinus" else len(OEM_CLASES)
    datos = pares(args.manifiesto)
    conteos = np.zeros(k, dtype=np.int64)
    for par in datos:
        _, mascara = leer(par, args.esquema)
        conteos += np.bincount(mascara.ravel(), minlength=k)
    pesos = torch.from_numpy(np.sqrt(conteos.max() / np.maximum(conteos, 1)).clip(1, 12).astype(np.float32))
    modelo = UNetResNet18(k, args.pesos_resnet18) if args.pesos_resnet18 else UNetMini(k)
    optim = torch.optim.Adam((p for p in modelo.parameters() if p.requires_grad), lr=0.002)
    for epoca in range(args.epocas):
        perdidas = []
        for indice in rng.permutation(len(datos)):
            for _ in range(args.recortes):
                rgb, mascara = leer(datos[indice], args.esquema, rng, args.tam)
                if args.aumentar:
                    rgb, mascara = aumentar(rgb, mascara, rng)
                x = torch.from_numpy(entrada_rgb(rgb))
                y = torch.from_numpy(mascara[None])
                optim.zero_grad()
                logits = modelo(x)
                if args.bordes_px:
                    perdida = perdida_con_bordes(
                        logits, y, pesos, peso_bordes(epoca, args.epocas), args.bordes_px,
                    )
                else:
                    perdida = f.cross_entropy(logits, y, weight=pesos)
                if args.pesos_resnet18 and args.esquema == "openearthmap":
                    clase_vial = (y == 4).float()
                    if clase_vial.any():
                        p = logits.softmax(dim=1)[:, 4]
                        dice = (2 * (p * clase_vial).sum() + 1) / (p.sum() + clase_vial.sum() + 1)
                        perdida = perdida + 0.5 * (1 - dice)
                perdida.backward()
                optim.step()
                perdidas.append(perdida.item())
        print(f"época {epoca + 1}/{args.epocas}, pérdida {np.mean(perdidas):.4f}", flush=True)

    args.destino.parent.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(
        modelo.eval(),
        torch.zeros(1, 3, 64, 64),
        args.destino,
        input_names=["rgb"],
        output_names=["logits"],
        dynamic_axes={"rgb": {2: "alto", 3: "ancho"}, "logits": {2: "alto", 3: "ancho"}},
        opset_version=17,
        dynamo=False,
    )
    exportado = onnx.load(args.destino)
    onnx.helper.set_model_props(
        exportado,
        {
            "platinus.clases": args.esquema,
            "platinus.version": args.version,
            "platinus.semilla": str(args.semilla),
            "platinus.bordes_px": str(args.bordes_px),
            "platinus.encoder": "resnet18-imagenet" if args.pesos_resnet18 else "unet-mini",
        },
    )
    onnx.checker.check_model(exportado)
    onnx.save(exportado, args.destino)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifiesto", type=Path)
    p.add_argument("destino", type=Path)
    p.add_argument("--esquema", choices=["openearthmap", "platinus"], default="openearthmap")
    p.add_argument("--version", required=True)
    p.add_argument("--epocas", type=int, default=5)
    p.add_argument("--recortes", type=int, default=4)
    p.add_argument("--tam", type=int, default=256)
    p.add_argument("--semilla", type=int, default=2701)
    p.add_argument("--hilos", type=int, default=2)
    p.add_argument("--aumentar", action="store_true")
    p.add_argument("--pesos-resnet18", type=Path, help="pesos ImageNet de TorchVision guardados en el equipo")
    p.add_argument("--bordes-px", type=int, default=0, help="radio del borde de asfalto (0 desactiva)")
    args = p.parse_args()
    if args.bordes_px < 0 or (args.bordes_px and args.esquema != "platinus"):
        p.error("bordes-px debe ser no negativo y requiere el esquema platinus cuando se activa")
    if min(args.epocas, args.recortes, args.tam, args.hilos) < 1:
        p.error("épocas, recortes, tamaño e hilos deben ser positivos")
    entrenar(args)


if __name__ == "__main__":
    main()
