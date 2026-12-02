"""Mide IoU y latencia CPU en un manifiesto de validación independiente."""

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from platinus.segmentacion import ASFALTO, CONCRETO, NOMBRES_CLASE, SegmentadorClasico
from platinus.segmentador_onnx import OEM_CLASES, SegmentadorONNX

from .entrenar_segmentador import cambio_gsd, desenfoque, jpeg, leer, pares, ruido_gaussiano

DEGRADACIONES = {
    "original": None,
    "ruido_s8": lambda a: ruido_gaussiano(a, 8),
    "desenfoque_r2": lambda a: desenfoque(a, 2),
    "jpeg_q70": lambda a: jpeg(a, 70),
    "jpeg_q30": lambda a: jpeg(a, 30),
    "gsd_x2": lambda a: cambio_gsd(a, 2),
}


def borde_interno(mascara, radio_px):
    """Banda interior para Boundary IoU, sin inventar bordes al cortar una imagen."""
    base = np.pad(mascara, radio_px, mode="edge")
    ventana = 2 * radio_px + 1
    erosion = np.lib.stride_tricks.sliding_window_view(base, (ventana, ventana)).all(axis=(-1, -2))
    return mascara & ~erosion


def evaluar(modelo, manifiesto, *, comparar_clasico=False, degradar=None):
    clases = OEM_CLASES if modelo.esquema == "openearthmap" else tuple(NOMBRES_CLASE.values())
    k = len(clases)
    matriz = np.zeros((k, k), np.int64)
    muestras = pares(manifiesto)
    inter_borde = union_borde = 0
    errores_superficie = []
    tiempos = []
    comparacion = np.zeros((2, 2), np.int64)
    comparacion_vial = np.zeros((2, 2), np.int64)
    clasico = SegmentadorClasico() if comparar_clasico else None
    clases_viales = (3, 4) if modelo.esquema == "openearthmap" else (ASFALTO, CONCRETO)
    for par in muestras:
        rgb, verdad = leer(par, modelo.esquema)
        pred_asfalto = np.empty(verdad.shape, dtype=bool) if modelo.esquema == "platinus" else None
        for y in range(0, rgb.shape[0], 512):
            for x in range(0, rgb.shape[1], 512):
                region = np.s_[y : y + 512, x : x + 512]
                imagen = rgb[region] if degradar is None else degradar(rgb[region])
                inicio = perf_counter()
                pred = modelo.probabilidades_origen(imagen).argmax(axis=0)
                if imagen.shape[:2] == (512, 512):
                    tiempos.append((perf_counter() - inicio) * 1000)
                if pred_asfalto is not None:
                    pred_asfalto[region] = pred == ASFALTO
                ids = verdad[region] * k + pred
                matriz += np.bincount(ids.ravel(), minlength=k * k).reshape((k, k))
                if clasico is not None:
                    # Prior uniforme. La verdad de referencia se usa solo para contabilizar IoU.
                    salida, _ = clasico.clasificar(imagen, np.ones(imagen.shape[:2], np.uint8))
                    pavimento_clasico = np.isin(salida, (ASFALTO, CONCRETO))
                    objetivo = np.isin(verdad[region], clases_viales)
                    for fila, predicho in enumerate(
                        (
                            np.isin(pred, clases_viales),
                            pavimento_clasico,
                        )
                    ):
                        comparacion[fila, 0] += np.count_nonzero(predicho & objetivo)
                        comparacion[fila, 1] += np.count_nonzero(predicho | objetivo)
                    if modelo.esquema == "openearthmap":
                        vialidad = verdad[region] == 4
                        for fila, predicho in enumerate((pred == 4, pavimento_clasico)):
                            comparacion_vial[fila, 0] += np.count_nonzero(predicho & vialidad)
                            comparacion_vial[fila, 1] += np.count_nonzero(predicho | vialidad)
        if pred_asfalto is not None:
            real = verdad == ASFALTO
            real_borde, pred_borde = borde_interno(real, 2), borde_interno(pred_asfalto, 2)
            inter_borde += np.count_nonzero(real_borde & pred_borde)
            union_borde += np.count_nonzero(real_borde | pred_borde)
            n_real = np.count_nonzero(real)
            if n_real:
                errores_superficie.append(100 * abs(np.count_nonzero(pred_asfalto) - n_real) / n_real)
    interseccion = matriz.diagonal()
    union = matriz.sum(axis=0) + matriz.sum(axis=1) - interseccion
    metricas = {
        "imagenes": len(muestras),
        "modelo": modelo.version,
        "esquema": modelo.esquema,
        "clases": clases,
        "confusion_filas_reales_columnas_predichas": matriz.tolist(),
        "iou_por_clase": {
            n: float(i / u) if u else None for n, i, u in zip(clases, interseccion, union, strict=True)
        },
    }
    if modelo.esquema == "platinus":
        error_medio = float(np.mean(errores_superficie)) if errores_superficie else None
        metricas["asfalto"] = {
            "boundary_iou_2px": inter_borde / union_borde if union_borde else None,
            "error_absoluto_medio_area_pct": error_medio,
            "imagenes_con_asfalto": len(errores_superficie),
        }
    if tiempos:
        metricas["latencia_cpu_512_ms"] = {
            "teselas": len(tiempos),
            "mediana": float(np.median(tiempos)),
            "p95": float(np.percentile(tiempos, 95)),
        }
    if clasico is not None:
        metricas["iou_union_clases_viales"] = {
            nombre: float(i / u) if u else None
            for nombre, (i, u) in zip(("onnx", "clasico_prior_uniforme"), comparacion, strict=True)
        }
        if modelo.esquema == "openearthmap":
            metricas["iou_vialidad_vs_clasico"] = {
                nombre: float(i / u) if u else None
                for nombre, (i, u) in zip(("onnx", "clasico_prior_uniforme"), comparacion_vial, strict=True)
            }
    return metricas


def robustez(modelo, manifiesto):
    """IoU medio de clases presentes por degradación sintética (mismo manifiesto)."""
    salida = {}
    for nombre, fn in DEGRADACIONES.items():
        iou = [v for v in evaluar(modelo, manifiesto, degradar=fn)["iou_por_clase"].values() if v is not None]
        salida[nombre] = float(np.mean(iou)) if iou else None
    return salida


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("modelo", type=Path)
    p.add_argument("manifiesto", type=Path)
    p.add_argument("--comparar-clasico", action="store_true")
    p.add_argument("--robustez", action="store_true", help="mIoU con ruido, JPEG, desenfoque y GSD")
    args = p.parse_args()
    if args.robustez:
        print(json.dumps(robustez(SegmentadorONNX(args.modelo), args.manifiesto), indent=2))
        return
    metricas = evaluar(SegmentadorONNX(args.modelo), args.manifiesto, comparar_clasico=args.comparar_clasico)
    print(json.dumps(metricas, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
