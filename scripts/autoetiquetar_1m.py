"""Entrena una cabeza DINOv2 a 1 m con consenso clásico/SAM2 y OpenEarthMap."""

import argparse
from pathlib import Path
from time import process_time

import numpy as np
from PIL import Image

from platinus import config, vision_banco, vision_fundacional
from platinus.segmentacion import ASFALTO, DESCONOCIDO, OTRO
from scripts import banco_comun
from scripts.entrenar_segmentador import leer, pares


def autoetiquetas(clasico, sam, corredor, validos):
    """Solo enseña positivos acordados en el corredor y negativos acordados fuera."""
    etiquetas = np.full(clasico.shape, -1, dtype=np.int8)
    a, b = clasico == ASFALTO, sam == ASFALTO
    etiquetas[a & b & corredor & validos] = 1
    etiquetas[~a & ~b & ~corredor & validos & (clasico != DESCONOCIDO) & (sam != DESCONOCIDO)] = 0
    return etiquetas


def _externa(par, gsd):
    rgb, mascara = leer(par, "openearthmap")
    alto, ancho = mascara.shape
    tam = (max(1, round(ancho * gsd)), max(1, round(alto * gsd)))
    img = np.asarray(Image.fromarray(rgb).resize(tam, Image.Resampling.BILINEAR))
    clases = np.asarray(Image.fromarray(mascara.astype(np.uint8)).resize(tam, Image.Resampling.NEAREST))
    etiquetas = np.full(clases.shape, -1, dtype=np.int8)
    etiquetas[clases == 4] = 1  # vialidad, proxy externo
    etiquetas[np.isin(clases, (1, 2, 5, 6, 7, 8))] = 0  # pavimento genérico y desconocido se ignoran
    return img, etiquetas


def _teselas(rgb, etiquetas, tam=160):
    for y in range(0, rgb.shape[0], tam):
        for x in range(0, rgb.shape[1], tam):
            region = np.s_[y:y + tam, x:x + tam]
            yield region, rgb[region], etiquetas[region]


def _muestra(rgb, etiqueta, rng, max_muestras):
    indices = []
    for clase in (0, 1):
        ids = np.flatnonzero(etiqueta.ravel() == clase)
        if len(ids):
            indices.extend(rng.choice(ids, min(len(ids), max_muestras), replace=False))
    if not indices:
        return None
    f = vision_fundacional._dino_feats(rgb, up=2)
    return f.reshape(f.shape[0], -1)[:, indices].T.copy(), etiqueta.ravel()[indices]


def _datos(ventanas, externos, gsd, verificar_tiempo):
    for v in ventanas:
        verificar_tiempo()
        rgb, prior, cor, _ = banco_comun.leer_ventana(v)
        clasico = vision_banco._clasico(rgb, prior, 1.0)
        sam = vision_fundacional.sam2_prompts(rgb, prior, 1.0)
        yield rgb, autoetiquetas(clasico, sam, cor, np.any(rgb != 0, axis=-1))
    for par in externos:
        verificar_tiempo()
        yield _externa(par, gsd)


def _entrenar(ventanas, externos, args, verificar_tiempo):
    import torch

    rng = np.random.default_rng(args.semilla)
    torch.manual_seed(args.semilla)
    cabeza = optim = None
    clases_vistas = set()
    for rgb, etiquetas in _datos(ventanas, externos, args.oem_gsd, verificar_tiempo):
        for _, tile, y in _teselas(rgb, etiquetas):
            verificar_tiempo()
            muestra = _muestra(tile, y, rng, args.muestras_por_clase)
            if muestra is None:
                continue
            f, etiquetas_muestra = muestra
            clases_vistas.update(np.unique(etiquetas_muestra))
            if cabeza is None:
                cabeza = torch.nn.Linear(f.shape[1], 1)
                optim = torch.optim.AdamW(cabeza.parameters(), lr=0.003)
            x, target = torch.from_numpy(f), torch.from_numpy(etiquetas_muestra.astype(np.float32))
            for _ in range(4):
                optim.zero_grad()
                loss = torch.nn.functional.binary_cross_entropy_with_logits(cabeza(x).flatten(), target)
                loss.backward()
                optim.step()
    if clases_vistas != {0, 1}:
        raise ValueError("La muestra de ajuste no contiene las dos clases")
    return cabeza.weight.detach().numpy().ravel(), float(cabeza.bias.detach().item())


def _predictor(peso, sesgo, verificar_tiempo):
    def predecir(rgb, prior, gsd):
        salida = np.full(rgb.shape[:2], DESCONOCIDO, dtype=np.uint8)
        for region, tile, _ in _teselas(rgb, salida):
            verificar_tiempo()
            valido = np.any(tile != 0, axis=-1)
            if not valido.any():
                continue
            f = vision_fundacional._dino_feats(tile, up=2)
            logit = np.einsum("c,chw->hw", peso, f) + sesgo
            salida[region] = np.where(valido, np.where(logit >= 0, ASFALTO, OTRO), DESCONOCIDO)
        return salida

    return predecir


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--oem", type=Path, required=True, help="manifiesto de entrenamiento OpenEarthMap")
    p.add_argument("--oem-gsd", type=float, required=True, help="GSD nativo verificado, común al manifiesto")
    p.add_argument("--salida", type=Path, default=config.DATA_DIR / "autoetiquetado_resultados.csv")
    p.add_argument("--referencia", type=Path, help="referencia adicional del banco")
    p.add_argument("--semilla", type=int, default=2701)
    p.add_argument("--muestras-por-clase", type=int, default=384)
    p.add_argument("--cpu-min", type=float, default=120)
    a = p.parse_args(argv)
    if not 0 < a.cpu_min <= 120 or not 0 < a.oem_gsd <= 1 or a.muestras_por_clase < 1:
        p.error("GSD entre 0 y 1 m; al menos una muestra por clase; límite de CPU hasta 120 min")
    ventanas = banco_comun.cargar_particion()
    ajuste = [v for v in ventanas if v.particion == "ajuste"]
    evaluacion = [v for v in ventanas if v.particion == "evaluacion"]
    if not ajuste or not evaluacion:
        p.error("hacen falta particiones separadas de ajuste y evaluación")
    faltan = {v.hoja for v in ventanas if not (config.DATA_DIR / "ortofotos" / f"{v.hoja}.tif").is_file()}
    if faltan:
        p.error(f"faltan {len(faltan)} hojas del banco en {config.DATA_DIR / 'ortofotos'}")
    limite = process_time() + 60 * a.cpu_min

    def verificar_tiempo():
        if process_time() >= limite:
            raise TimeoutError("límite de tiempo de CPU alcanzado")

    peso, sesgo = _entrenar(ajuste, pares(a.oem), a, verificar_tiempo)
    filas = banco_comun.evaluar_metodo(_predictor(peso, sesgo, verificar_tiempo), evaluacion, a.referencia)
    verificar_tiempo()
    if not filas:
        raise ValueError("El banco no produjo resultados de evaluación")
    banco_comun.guardar(filas, a.salida)
    print(f"{len(filas)} resultados de evaluación -> {a.salida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
