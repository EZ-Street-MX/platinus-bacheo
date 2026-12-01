"""Mide IoU por clase en un manifiesto de validación independiente."""

import argparse
import json
from pathlib import Path

import numpy as np

from platinus.segmentacion import NOMBRES_CLASE
from platinus.segmentador_onnx import OEM_CLASES, SegmentadorONNX

from .entrenar_segmentador import leer, pares


def evaluar(modelo, manifiesto):
    clases = OEM_CLASES if modelo.esquema == "openearthmap" else tuple(NOMBRES_CLASE.values())
    k = len(clases)
    matriz = np.zeros((k, k), np.int64)
    muestras = pares(manifiesto)
    for par in muestras:
        rgb, verdad = leer(par, modelo.esquema)
        for y in range(0, rgb.shape[0], 512):
            for x in range(0, rgb.shape[1], 512):
                region = np.s_[y : y + 512, x : x + 512]
                pred = modelo.probabilidades_origen(rgb[region]).argmax(axis=0)
                ids = verdad[region] * k + pred
                matriz += np.bincount(ids.ravel(), minlength=k * k).reshape((k, k))
    interseccion = matriz.diagonal()
    union = matriz.sum(axis=0) + matriz.sum(axis=1) - interseccion
    return {
        "imagenes": len(muestras),
        "modelo": modelo.version,
        "esquema": modelo.esquema,
        "iou_por_clase": {
            n: float(i / u) if u else None for n, i, u in zip(clases, interseccion, union, strict=True)
        },
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("modelo", type=Path)
    p.add_argument("manifiesto", type=Path)
    args = p.parse_args()
    print(json.dumps(evaluar(SegmentadorONNX(args.modelo), args.manifiesto), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
