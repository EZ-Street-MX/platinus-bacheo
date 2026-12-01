"""Entrena U-Net pequeña desde un manifiesto JSONL de ortofotos y máscaras locales."""

import argparse
import json
from pathlib import Path

import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.warp import transform_geom
from rasterio.windows import Window

from platinus.segmentacion import N_CLASES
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
    modelo = UNetMini(k)
    optim = torch.optim.Adam(modelo.parameters(), lr=0.002)
    for epoca in range(args.epocas):
        perdidas = []
        for indice in rng.permutation(len(datos)):
            for _ in range(args.recortes):
                rgb, mascara = leer(datos[indice], args.esquema, rng, args.tam)
                x = torch.from_numpy(entrada_rgb(rgb))
                y = torch.from_numpy(mascara[None])
                optim.zero_grad()
                perdida = f.cross_entropy(modelo(x), y, weight=pesos)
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
    args = p.parse_args()
    if min(args.epocas, args.recortes, args.tam, args.hilos) < 1:
        p.error("épocas, recortes, tamaño e hilos deben ser positivos")
    entrenar(args)


if __name__ == "__main__":
    main()
