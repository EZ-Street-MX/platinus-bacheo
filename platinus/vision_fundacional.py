"""Segmentadores fundacionales OPCIONALES (SAM2-tiny con prompts desde el prior; DINOv2 auto-supervisado).

Misma interfaz que vision_alt: f(rgb, prior, gsd_m) -> clases uint8 del contrato
(0 desconocido · 1 asfalto · 5 vegetación · 6 otro). APAGADO por defecto: ``config.FUND_ACTIVO`` (variable
PLATINUS_VISION_FUNDACIONAL=1). Imports pesados (torch/transformers) perezosos; los pesos se leen de
``models/hf`` (fuera de git) y nunca se descargan aquí. Resultados: docs/research/vision-fundacional.md.

Idea común: el eje OSM suele estar desfasado respecto a la ortofoto (hasta ~8 m en INEGI 2010), de modo que un
prompt sobre el eje cae en acotamiento/terracería y SAM segmenta esa superficie. Primero se ajusta cada tramo
lateralmente a la franja más oscura (pavimento) y se exige contraste con los flancos; sin contraste el tramo
queda INCIERTO (clase 0), nunca asfalto.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from . import config
from .segmentacion import ASFALTO, DESCONOCIDO, OTRO, VEGETACION

_CACHE: dict = {}


def activo() -> bool:
    return bool(config.FUND_ACTIVO)


def _entorno_hf() -> None:
    """Pesos solo locales: debe fijarse ANTES de importar transformers/huggingface_hub."""
    os.environ.setdefault("HF_HOME", str(Path(config.FUND_MODELOS_DIR).resolve()))
    os.environ.setdefault("HF_HUB_OFFLINE", "1")


def _lum(rgb: np.ndarray) -> np.ndarray:
    from scipy.ndimage import gaussian_filter

    return gaussian_filter(rgb[..., :3].astype(np.float32).mean(-1), 1.0)


# ------------------------------------------------------------------ geometría local desde el prior


def tramos_prior(prior: np.ndarray, paso_px: int = 15, radio_px: int = 10, min_px: int = 30) -> list[dict]:
    """Centros locales del prior (rejilla de paso_px): centroide, dirección principal (PCA) y normal."""
    h, w = prior.shape
    ys, xs = np.nonzero(prior)
    out = []
    if len(ys) == 0:
        return out
    celda = (ys // paso_px) * (w // paso_px + 1) + xs // paso_px
    for c in np.unique(celda):
        m = celda == c
        cy, cx = ys[m].mean(), xs[m].mean()
        near = (ys - cy) ** 2 + (xs - cx) ** 2 <= (radio_px + paso_px) ** 2
        if near.sum() < min_px:
            continue
        p = np.stack([xs[near] - xs[near].mean(), ys[near] - ys[near].mean()], 1).astype(np.float64)
        ev, vec = np.linalg.eigh(p.T @ p)
        d = vec[:, 1]
        out.append({"x": float(cx), "y": float(cy), "dx": float(d[0]), "dy": float(d[1])})
    return out


def ajustar_tramos(
    rgb: np.ndarray,
    prior: np.ndarray,
    gsd_m: float | None = 1.0,
    busca_m: float | None = None,
    ancho_m: float | None = None,
    span_m: float = 8.0,
) -> list[dict]:
    """Añade a cada tramo ``k`` (desplazamiento lateral, m) a la franja más oscura de ancho_m en ±busca_m y
    ``contraste`` (L flancos - L franja, niveles 0-255) para decidir si la vía se ve en la imagen."""
    from scipy.ndimage import map_coordinates

    g = gsd_m or 1.0
    busca = (busca_m or config.FUND_BUSCA_M) / g
    ancho = max(3, int(round((ancho_m or config.FUND_ANCHO_M) / g)))
    lum = _lum(rgb)
    ks = np.arange(-busca, busca + 0.1, 1.0)
    ss = np.linspace(-span_m / g, span_m / g, 9)
    out = []
    for t in tramos_prior(prior):
        nx, ny = -t["dy"], t["dx"]
        xx = t["x"] + ss[:, None] * t["dx"] + ks[None, :] * nx
        yy = t["y"] + ss[:, None] * t["dy"] + ks[None, :] * ny
        prof = (
            map_coordinates(lum, [yy.ravel(), xx.ravel()], order=1, mode="nearest").reshape(xx.shape).mean(0)
        )
        sc = np.convolve(prof, np.ones(ancho) / ancho, mode="same")
        sc[: ancho // 2] = 1e9
        sc[len(sc) - ancho // 2 :] = 1e9
        i0 = int(np.argmin(sc))
        ok = sc <= sc[i0] + 3.0  # meseta del mínimo (pavimento más ancho que la ventana): centro de la meseta
        a, b = i0, i0
        while a > 0 and ok[a - 1]:
            a -= 1
        while b < len(sc) - 1 and ok[b + 1]:
            b += 1
        i = (a + b) // 2
        fl = [
            j
            for j in range(len(ks))
            if abs(ks[j] - ks[i]) >= ancho / 2 + 2 and abs(ks[j] - ks[i]) <= ancho / 2 + 6
        ]
        contraste = float(prof[fl].mean() - sc[i]) if fl else 0.0
        out.append({**t, "k": float(ks[i]), "contraste": contraste})
    return out


def nucleo_ajustado(
    tramos: list[dict], shape: tuple[int, int], ancho_px: float = 3.0, paso_px: int = 15
) -> np.ndarray:
    """Máscara del eje ajustado (franja de ancho_px) a partir de los tramos con contraste suficiente."""
    m = np.zeros(shape, bool)
    t_ = np.arange(-paso_px / 2, paso_px / 2 + 0.1, 0.5)
    u_ = np.arange(-ancho_px / 2, ancho_px / 2 + 0.1, 0.5)
    for t in tramos:
        if t["contraste"] < config.FUND_CONTRASTE_MIN:
            continue
        nx, ny = -t["dy"], t["dx"]
        cx, cy = t["x"] + t["k"] * nx, t["y"] + t["k"] * ny
        x = cx + t_[:, None] * t["dx"] + u_[None, :] * nx
        y = cy + t_[:, None] * t["dy"] + u_[None, :] * ny
        xi, yi = np.round(x).astype(int).ravel(), np.round(y).astype(int).ravel()
        ok = (xi >= 0) & (xi < shape[1]) & (yi >= 0) & (yi < shape[0])
        m[yi[ok], xi[ok]] = True
    return m


def _exg(rgb):
    a = rgb[..., :3].astype(np.float32) / 255.0
    return (2 * a[..., 1] - a[..., 0] - a[..., 2]) / np.maximum(a.sum(-1), 1e-6)


# ------------------------------------------------------------------ SAM2-tiny


def _sam():
    if "sam" not in _CACHE:
        _entorno_hf()
        import torch
        from transformers import Sam2Model, Sam2Processor

        torch.set_num_threads(config.FUND_HILOS)
        rep = config.FUND_SAM_REPO
        _CACHE["sam"] = (Sam2Model.from_pretrained(rep).eval(), Sam2Processor.from_pretrained(rep))
    return _CACHE["sam"]


def grupos_prompts(
    tramos: list[dict], shape: tuple[int, int], gsd_m: float | None = 1.0
) -> tuple[list, list]:
    """Por tramo con contraste: 3 puntos positivos sobre el eje ajustado y 2 negativos laterales."""
    g = gsd_m or 1.0
    span, neg = config.FUND_SPAN_M / g, config.FUND_NEG_M / g
    G, idx = [], []
    for i, t in enumerate(tramos):
        if t["contraste"] < config.FUND_CONTRASTE_MIN:
            continue
        nx, ny = -t["dy"], t["dx"]
        cx, cy = t["x"] + t["k"] * nx, t["y"] + t["k"] * ny
        P = [(cx + o * t["dx"], cy + o * t["dy"], 1) for o in (-span, 0, span)]
        P += [(cx + s * neg * nx, cy + s * neg * ny, 0) for s in (1, -1)]
        if all(0 <= x < shape[1] and 0 <= y < shape[0] for x, y, _ in P):
            G.append(P)
            idx.append(i)
    return G, idx


def _sam_lote(crop, G, lote=16):
    import torch

    m, p = _sam()
    out, ious = [], []
    with torch.no_grad():
        emb = m.get_image_embeddings(p(images=crop, return_tensors="pt")["pixel_values"])
        for i in range(0, len(G), lote):
            g = G[i : i + lote]
            pts = [[[[q[0], q[1]] for q in x] for x in g]]
            lab = [[[q[2] for q in x] for x in g]]
            ii = p(images=crop, input_points=pts, input_labels=lab, return_tensors="pt")
            o = m(
                image_embeddings=emb,
                input_points=ii["input_points"],
                input_labels=ii["input_labels"],
                multimask_output=True,
            )
            out.append(
                p.post_process_masks(o.pred_masks, ii["original_sizes"], binarize=True)[0]
                .numpy()
                .astype(bool)
            )
            ious.append(o.iou_scores[0].numpy())
    return np.concatenate(out), np.concatenate(ious)


def sam2_prompts(rgb: np.ndarray, prior: np.ndarray, gsd_m: float | None = 1.0) -> np.ndarray:
    """SAM2-tiny con prompts ajustados; ventanas de FUND_VENTANA_M m (re-escaladas a 1024 px)."""
    h, w = prior.shape
    g = gsd_m or 1.0
    clases = np.full((h, w), OTRO, np.uint8)
    nodata = (rgb[..., :3] == config.SEG_NODATA_RGB).all(-1)
    clases[_exg(rgb) > config.SEG_EXG_VEGETACION] = VEGETACION
    tramos = ajustar_tramos(rgb, prior, g)
    G, idx = grupos_prompts(tramos, (h, w), g)
    inc = np.zeros((h, w), bool)
    # tramos sin contraste: la vía no se corrobora en la imagen -> incierto en su entorno, no asfalto
    for t in tramos:
        if t["contraste"] < config.FUND_CONTRASTE_MIN:
            yy, xx = int(round(t["y"])), int(round(t["x"]))
            r = int(8 / g)
            inc[max(yy - r, 0) : yy + r, max(xx - r, 0) : xx + r] = True
    asf = np.zeros((h, w), bool)
    if G:
        tile = int(min(config.FUND_VENTANA_M / g, min(h, w)))
        pend, orig = (
            set(range(len(G))),
            [(y, x) for y in range(0, h - tile + 1, tile // 2) for x in range(0, w - tile + 1, tile // 2)],
        )
        if not orig:
            orig = [(0, 0)]

        def cont(i, y, x, mg=6):
            return all(x + mg <= q[0] < x + tile - mg and y + mg <= q[1] < y + tile - mg for q in G[i])

        while pend:
            y, x = max(orig, key=lambda o: sum(cont(i, *o) for i in pend))
            ids = [i for i in pend if cont(i, y, x)]
            if not ids:
                break
            pend -= set(ids)
            M, io = _sam_lote(
                rgb[y : y + tile, x : x + tile, :3], [[(q[0] - x, q[1] - y, q[2]) for q in G[i]] for i in ids]
            )
            for n, i in enumerate(ids):
                t = tramos[idx[i]]
                cx = t["x"] + t["k"] * -t["dy"] - x
                cy = t["y"] + t["k"] * t["dx"] - y
                yy, xx = np.mgrid[0:tile, 0:tile]
                nx, ny = -t["dy"], t["dx"]
                lejos = np.abs((xx - cx) * nx + (yy - cy) * ny) > config.FUND_DESBORDE_M / g  # lateral al eje
                ok = None
                for j in np.argsort(-io[n]):
                    m = M[n, j]
                    if io[n, j] >= config.FUND_IOU_MIN and (m & lejos).sum() <= 0.05 * max(m.sum(), 1):
                        ok = m
                        break
                full = np.zeros((h, w), bool)
                if ok is not None:
                    full[y : y + tile, x : x + tile] = ok
                    asf |= full
                else:  # SAM no entrega una máscara compacta y confiable -> incierto
                    cerca = ~lejos & (
                        np.abs((xx - cx) * t["dx"] + (yy - cy) * t["dy"]) <= config.FUND_SPAN_M / g
                    )
                    inc[y : y + tile, x : x + tile] |= cerca
    asf &= ~nodata
    clases[asf] = ASFALTO
    clases[inc & ~asf] = DESCONOCIDO
    clases[nodata] = DESCONOCIDO
    return clases


# ------------------------------------------------------------------ DINOv2 + clasificador auto-supervisado


def _dino_feats(rgb, up=None):
    """Features por píxel (C,H,W); con escala > 3 se procesa por ventanas para acotar memoria."""
    up = up or config.FUND_DINO_ESCALA
    h, w = rgb.shape[:2]
    vent = int(config.FUND_VENTANA_M)
    if up <= 3 or max(h, w) <= vent:
        return _dino_ventana(rgb, up)
    out = None
    for y in range(0, h, vent):
        for x in range(0, w, vent):
            f = _dino_ventana(rgb[y : y + vent, x : x + vent], up)
            if out is None:
                out = np.zeros((f.shape[0], h, w), np.float32)
            out[:, y : y + f.shape[1], x : x + f.shape[2]] = f
    return out


def _dino_ventana(rgb, up):
    _entorno_hf()
    import torch
    import torch.nn.functional as F
    from transformers import AutoModel

    if "dino" not in _CACHE:
        torch.set_num_threads(config.FUND_HILOS)
        _CACHE["dino"] = AutoModel.from_pretrained(config.FUND_DINO_REPO).eval()
    mean, std = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)
    x = torch.from_numpy(((rgb[..., :3].astype(np.float32) / 255 - mean) / std).transpose(2, 0, 1))[None]
    nh, nw = (rgb.shape[0] * up // 14) * 14, (rgb.shape[1] * up // 14) * 14
    x = F.interpolate(x, size=(nh, nw), mode="bilinear", align_corners=False)
    with torch.no_grad():
        hdn = _CACHE["dino"](pixel_values=x).last_hidden_state[0, 1:]
    f = hdn.reshape(nh // 14, nw // 14, -1).permute(2, 0, 1)[None]
    return F.interpolate(f, size=rgb.shape[:2], mode="bilinear", align_corners=False)[0].numpy()


def _mahalanobis_nucleo(rgb: np.ndarray, nucleo: np.ndarray) -> np.ndarray:
    """Distancia de Mahalanobis² en Lab (mediana 3x3) al color de los píxeles del núcleo ajustado."""
    from scipy.ndimage import median_filter

    from .vision_alt import rgb_a_lab

    a = rgb[..., :3].astype(np.float32) / 255.0
    lab = rgb_a_lab(np.stack([median_filter(a[..., i], 3) for i in range(3)], -1))
    P = lab[nucleo].astype(np.float64)
    mu, cov = P.mean(0), np.cov(P.T) + np.diag([4.0, 1.0, 1.0])  # piso de varianza: marcas/desgaste
    d = lab.reshape(-1, 3) - mu
    return np.einsum("ni,ij,nj->n", d, np.linalg.inv(cov), d).reshape(nucleo.shape)


def dino_lr(rgb: np.ndarray, prior: np.ndarray, gsd_m: float | None = 1.0) -> np.ndarray:
    """DINOv2 por parche + regresión logística con píxeles del eje ajustado (positivos) y del anillo lejano
    (negativos), sin etiquetado manual. Validación cruzada espacial: si no separa, todo incierto."""
    from scipy.ndimage import binary_dilation
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score

    h, w = prior.shape
    g = gsd_m or 1.0
    nodata = (rgb[..., :3] == config.SEG_NODATA_RGB).all(-1)
    clases = np.full((h, w), OTRO, np.uint8)
    clases[_exg(rgb) > config.SEG_EXG_VEGETACION] = VEGETACION
    tramos = ajustar_tramos(rgb, prior, g)
    pos = nucleo_ajustado(tramos, (h, w), 3.0 / g) & ~nodata
    if pos.sum() < config.SEG_MIN_PIXELES_AJUSTE:
        clases[:] = DESCONOCIDO
        return clases
    it = max(1, int(12 / g))
    cerca = binary_dilation(pos | prior.astype(bool), iterations=it)
    anillo = binary_dilation(cerca, iterations=max(1, int(8 / g))) & ~cerca & ~nodata
    if anillo.sum() < 200:
        clases[:] = DESCONOCIDO
        return clases
    F_ = _dino_feats(rgb)
    X = F_.reshape(F_.shape[0], -1).T
    X = (X - X.mean(0)) / (X.std(0) + 1e-6)
    rng = np.random.default_rng(0)
    ip, ineg = np.flatnonzero(pos.ravel()), np.flatnonzero(anillo.ravel())
    ip = rng.choice(ip, min(len(ip), 6000), replace=False)
    ineg = rng.choice(ineg, min(len(ineg), 6000), replace=False)
    yy = np.concatenate([np.ones(len(ip)), np.zeros(len(ineg))])
    ii = np.concatenate([ip, ineg])
    bloque = (ii // w) * 4 // h  # 4 bloques espaciales por fila
    aucs = []
    for b in range(4):
        te = bloque == b
        if te.sum() < 50 or len(np.unique(yy[te])) < 2 or len(np.unique(yy[~te])) < 2:
            continue
        clf = LogisticRegression(C=0.1, max_iter=200, class_weight="balanced").fit(X[ii[~te]], yy[~te])
        aucs.append(roc_auc_score(yy[te], clf.decision_function(X[ii[te]])))
    if not aucs or np.mean(aucs) < config.FUND_AUC_MIN:
        clases[:] = DESCONOCIDO  # el eje no se corrobora en la imagen
        clases[nodata] = DESCONOCIDO
        return clases
    clf = LogisticRegression(C=0.1, max_iter=200, class_weight="balanced").fit(X[ii], yy)
    p = clf.predict_proba(X)[:, 1].reshape(h, w)
    zona = binary_dilation(cerca, iterations=max(1, int(6 / g)))
    # DINOv2: semántica/conectividad (parche ~5 m, incluye acotamiento); el color del núcleo fija el borde
    m2 = _mahalanobis_nucleo(rgb, pos)
    fino = m2 < config.FUND_CHI2_ASFALTO
    clases[(p > 0.5) & zona & fino] = ASFALTO
    clases[(p > 0.5) & zona & ~fino & (m2 < 2 * config.FUND_CHI2_ASFALTO)] = DESCONOCIDO
    clases[(p > 0.3) & (p <= 0.5) & zona & fino] = DESCONOCIDO
    clases[nodata] = DESCONOCIDO
    return clases


def combinar(sam: np.ndarray, dino: np.ndarray) -> np.ndarray:
    """Consenso conservador: asfalto = ambos; si solo uno marca asfalto o alguno marca incierto -> 0."""
    c = np.where(sam == ASFALTO, np.where(dino == ASFALTO, ASFALTO, DESCONOCIDO), OTRO).astype(np.uint8)
    c[(dino == ASFALTO) & (sam != ASFALTO)] = DESCONOCIDO
    c[((sam == DESCONOCIDO) | (dino == DESCONOCIDO)) & (c != ASFALTO)] = DESCONOCIDO
    c[(sam == VEGETACION) & (dino == VEGETACION)] = VEGETACION
    return c


def consenso(rgb: np.ndarray, prior: np.ndarray, gsd_m: float | None = 1.0) -> np.ndarray:
    return combinar(sam2_prompts(rgb, prior, gsd_m), dino_lr(rgb, prior, gsd_m))


METODOS = {"sam2_prompts": sam2_prompts, "dino_lr": dino_lr, "consenso": consenso}
