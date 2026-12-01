"""Inferencia local ONNX compatible con el contrato de siete clases de PLATINUS."""

import os
from pathlib import Path

import numpy as np

from . import cache_medicion, config
from .segmentacion import (
    ASFALTO,
    CONCRETO,
    DESCONOCIDO,
    N_CLASES,
    OTRO,
    VEGETACION,
    SegmentadorClasico,
)

OEM_CLASES = (
    "desconocido",
    "suelo",
    "césped",
    "pavimento",
    "vialidad",
    "árbol",
    "agua",
    "cultivo",
    "edificio",
)


def proveedores(disponibles: list[str] | None = None) -> list[str]:
    """CPU por defecto; PLATINUS_ONNX_PROVIDERS="cuda,dml" (o nombres completos) los pide si existen."""
    alias = {"cpu": "CPUExecutionProvider", "cuda": "CUDAExecutionProvider", "dml": "DmlExecutionProvider"}
    if disponibles is None:
        import onnxruntime as ort

        disponibles = ort.get_available_providers()
    pedidos = [p.strip() for p in os.getenv("PLATINUS_ONNX_PROVIDERS", "cpu").split(",") if p.strip()]
    elegidos = [alias.get(p.lower(), p) for p in pedidos]
    elegidos = [p for p in elegidos if p in disponibles and p != "CPUExecutionProvider"]
    return [*elegidos, "CPUExecutionProvider"]


def proveedores_ort(disponibles: list[str] | None = None) -> list:
    """Como `proveedores`, pero con opciones: PLATINUS_DML_DEVICE=<n> fija el adaptador de DirectML
    (0 suele ser la gráfica integrada; ver docs/GPU.md)."""
    dispositivo = os.getenv("PLATINUS_DML_DEVICE", "").strip()
    salida: list = []
    for p in proveedores(disponibles):
        if p == "DmlExecutionProvider" and dispositivo:
            if not dispositivo.isdigit():
                raise ValueError("PLATINUS_DML_DEVICE debe ser un entero >= 0")
            salida.append((p, {"device_id": int(dispositivo)}))
        else:
            salida.append(p)
    return salida


def entrada_rgb(rgb: np.ndarray) -> np.ndarray:
    if rgb.ndim != 3 or rgb.shape[2] < 3 or not all(rgb.shape[:2]):
        raise ValueError("rgb debe ser (H,W,C>=3), con ancho y alto positivos")
    divisor = 255 if rgb.dtype == np.uint8 else 65535 if rgb.dtype == np.uint16 else 1
    return np.ascontiguousarray(rgb[..., :3].transpose(2, 0, 1)[None], dtype=np.float32) / divisor


class SegmentadorONNX:
    nombre = "segmentador_onnx"

    def __init__(self, ruta_modelo: str | Path):
        import onnxruntime as ort

        opciones = ort.SessionOptions()
        opciones.intra_op_num_threads = 1
        opciones.inter_op_num_threads = 1
        self.sesion = ort.InferenceSession(str(ruta_modelo), opciones, providers=proveedores_ort())
        entradas, salidas = self.sesion.get_inputs(), self.sesion.get_outputs()
        if len(entradas) != 1 or len(salidas) != 1:
            raise ValueError("El modelo ONNX debe tener una entrada RGB y una salida de logits")
        self.entrada = entradas[0].name
        self.salida = salidas[0].name
        meta = self.sesion.get_modelmeta().custom_metadata_map
        self.esquema = meta.get("platinus.clases", "platinus")
        if self.esquema not in {"platinus", "openearthmap"}:
            raise ValueError("Esquema ONNX desconocido")
        self.firma_pesos = cache_medicion.firma(Path(ruta_modelo))
        self.version = meta.get("platinus.version", Path(ruta_modelo).stem)
        self.clasico = SegmentadorClasico()

    def probabilidades_origen(self, rgb: np.ndarray) -> np.ndarray:
        entrada = entrada_rgb(rgb)
        logits = self.sesion.run([self.salida], {self.entrada: entrada})[0]
        k = N_CLASES if self.esquema == "platinus" else len(OEM_CLASES)
        if logits.shape != (1, k, *rgb.shape[:2]) or not np.isfinite(logits).all():
            raise ValueError("El modelo ONNX devolvió logits inválidos (esperado 1,K,H,W)")
        logits = logits[0].astype(np.float32)
        exp = np.exp(logits - logits.max(axis=0, keepdims=True))
        return exp / exp.sum(axis=0, keepdims=True)

    def predecir_con_diagnostico(self, rgb, prior):
        probs = self.probabilidades_origen(rgb)
        diag = {"banderas": []}
        if self.esquema == "openearthmap":
            origen = probs
            probs = np.zeros((N_CLASES, *rgb.shape[:2]), dtype=np.float32)
            probs[VEGETACION] = origen[[2, 5, 7]].sum(axis=0)
            probs[OTRO] = origen[[1, 6, 8]].sum(axis=0)
            probs[DESCONOCIDO] = origen[0] + origen[3] + origen[4]
            diag["banderas"].append("material_pavimento_heuristico")
            if prior is not None and np.any(prior):
                clases, ajuste = self.clasico.clasificar(rgb, prior)
                if ajuste["dos_grupos"]:
                    for k in (ASFALTO, CONCRETO):
                        mask = clases == k
                        probs[k, mask] = origen[4, mask]
                        probs[DESCONOCIDO, mask] -= origen[4, mask]
                else:
                    diag["banderas"].append("concreto_no_separable")
        nodata = (rgb[..., :3] == config.SEG_NODATA_RGB).all(axis=-1)
        probs[:, nodata] = 0
        probs[DESCONOCIDO, nodata] = 1
        return probs, diag

    def predecir(self, rgb: np.ndarray, prior: np.ndarray | None) -> np.ndarray:
        return self.predecir_con_diagnostico(rgb, prior)[0]
