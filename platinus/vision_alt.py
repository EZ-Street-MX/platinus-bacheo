"""Segmentadores alternativos locales (numpy puro, sin pesos) para el banco de visión a 1 m.

Ambos usan semilla en el prior (eje OSM) y espacio Lab + textura; salida: clases uint8 del contrato
(0 desconocido · 1 asfalto · 2 concreto · 5 vegetación · 6 otro). Banda ambigua -> desconocido (incierto).
"""

from __future__ import annotations

import numpy as np

from . import config
from .segmentacion import (
    ASFALTO,
    CONCRETO,
    DESCONOCIDO,
    OTRO,
    VEGETACION,
    componentes_conectados,
    filtro_moda,
    textura_local,
)


def rgb_a_lab(a: np.ndarray) -> np.ndarray:
    """a: (H,W,3) float [0,1] sRGB -> Lab D65 (L 0-100)."""
    lin = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = lin @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def _prep(rgb: np.ndarray, gsd_m: float | None):
    a = rgb[..., :3].astype(np.float32) / (255.0 if rgb.dtype == np.uint8 else 1.0)
    nodata = (rgb[..., :3] == config.SEG_NODATA_RGB).all(-1)
    lab = rgb_a_lab(a)
    tex = textura_local(a.max(-1), config.px_gsd(config.SEG_VENTANA_TEXTURA_PX, gsd_m, 3))
    s = np.maximum(a.sum(-1), 1e-6)
    exg = (2 * a[..., 1] - a[..., 0] - a[..., 2]) / s
    feats = np.concatenate([lab / np.array([25.0, 6.0, 6.0]), (tex * 40)[..., None]], -1).astype(np.float32)
    return a, lab, exg, nodata, feats


def _cerrar(clases: np.ndarray, prior_b: np.ndarray, gsd_m: float | None) -> np.ndarray:
    clases = filtro_moda(clases, config.px_gsd(config.SEG_MODA_PX, gsd_m))
    for k in (ASFALTO, CONCRETO):
        etiq, n = componentes_conectados(clases == k)
        if n:
            sol = np.bincount(etiq[prior_b].ravel(), minlength=n + 1)
            bueno = sol >= config.SEG_MIN_SOLAPE_PRIOR_PX
            bueno[0] = True
            clases[~bueno[etiq] & (etiq > 0)] = OTRO
    return clases


def _clases_comunes(clases, exg, lab, nodata):
    clases[(lab[..., 0] < config.SEG_V_SOMBRA * 100 * 0.9) | nodata] = DESCONOCIDO
    return clases


def kmeans_lab(
    rgb: np.ndarray, prior: np.ndarray | None, gsd_m: float | None = 1.0, k: int = 5
) -> np.ndarray:
    """k-means en Lab+textura; init: mediana del prior + farthest-point; asfalto = cluster del eje."""
    _, lab, exg, nodata, f = _prep(rgb, gsd_m)
    h, w = nodata.shape
    pb = np.zeros((h, w), bool) if prior is None else prior.astype(bool)
    X = f.reshape(-1, 4)
    rng = np.random.default_rng(0)
    idx = rng.choice(len(X), min(40000, len(X)), replace=False)
    S = X[idx]
    semilla = (
        np.median(f[pb & ~nodata], 0)
        if (pb & ~nodata).sum() >= config.SEG_MIN_PIXELES_AJUSTE
        else np.median(S, 0)
    )
    C = [semilla]
    for _ in range(k - 1):
        d = np.min([((S - c) ** 2).sum(1) for c in C], 0)
        C.append(S[d.argmax()])
    C = np.array(C, np.float32)
    for _ in range(20):
        e = ((S[:, None] - C[None]) ** 2).sum(-1).argmin(1)
        for j in range(k):
            if (e == j).sum() > 20:
                C[j] = S[e == j].mean(0)
    d = ((X[:, None] - C[None]) ** 2).sum(-1)
    asig = d.argmin(1)
    ordenado = np.sort(d, 1)
    razon = np.sqrt(ordenado[:, 0] / np.maximum(ordenado[:, 1], 1e-9)).reshape(h, w)
    asig = asig.reshape(h, w)
    cuenta = (
        np.bincount(asig[pb & ~nodata], minlength=k) if pb.any() else np.bincount(asig.ravel(), minlength=k)
    )
    ca = int(cuenta.argmax())
    cl_exg = np.array([exg[asig == j].mean() if (asig == j).any() else 0 for j in range(k)])
    cl_L = C[:, 0] * 25
    clases = np.full((h, w), OTRO, np.uint8)
    for j in range(k):
        m = asig == j
        if j == ca:
            clases[m] = ASFALTO
        elif cl_exg[j] > config.SEG_EXG_VEG_TEXTURA:
            clases[m] = VEGETACION
        elif cl_L[j] < config.SEG_V_SOMBRA * 100:
            clases[m] = DESCONOCIDO
        elif cl_L[j] > cl_L[ca] + 8 and abs(C[j, 1] - C[ca, 1]) * 6 < 6 and abs(C[j, 2] - C[ca, 2]) * 6 < 8:
            clases[m] = CONCRETO
    clases[(clases == ASFALTO) & (razon > 0.85)] = DESCONOCIDO  # frontera ambigua entre clusters
    clases = _clases_comunes(clases, exg, lab, nodata)
    return _cerrar(clases, pb, gsd_m)


def gmm_lab(rgb: np.ndarray, prior: np.ndarray | None, gsd_m: float | None = 1.0) -> np.ndarray:
    """GMM de 2 componentes (EM, cov. completa) ajustado SOLO a píxeles del eje (excluye veg./sombra);
    asfalto = Mahalanobis² del componente dominante bajo chi2(4, .99); hasta chi2(4,.999) = incierto."""
    _, lab, exg, nodata, f = _prep(rgb, gsd_m)
    h, w = nodata.shape
    pb = np.zeros((h, w), bool) if prior is None else prior.astype(bool)
    ok = pb & ~nodata & (exg < config.SEG_EXG_VEG_TEXTURA) & (lab[..., 0] > config.SEG_V_SOMBRA * 100)
    clases = np.full((h, w), OTRO, np.uint8)
    if ok.sum() < config.SEG_MIN_PIXELES_AJUSTE:
        clases[nodata] = DESCONOCIDO
        return clases
    P = f[ok].astype(np.float64)
    lo = P[:, 0] > np.median(P[:, 0])
    mu = np.array([P[~lo].mean(0), P[lo].mean(0)])
    cov = np.array([np.cov(P[~lo].T) + 1e-4 * np.eye(4), np.cov(P[lo].T) + 1e-4 * np.eye(4)])
    pi = np.array([0.5, 0.5])

    def logp(X, j):
        d = X - mu[j]
        ci = np.linalg.inv(cov[j])
        m2 = np.einsum("ni,ij,nj->n", d, ci, d)
        return -0.5 * (m2 + np.log(np.linalg.det(cov[j])) + 4 * np.log(2 * np.pi)), m2

    for _ in range(25):
        lp = np.stack([np.log(pi[j] + 1e-12) + logp(P, j)[0] for j in range(2)], 1)
        r = np.exp(lp - lp.max(1, keepdims=True))
        r /= r.sum(1, keepdims=True)
        nk = r.sum(0) + 1e-9
        pi = nk / nk.sum()
        mu = (r.T @ P) / nk[:, None]
        for j in range(2):
            d = P - mu[j]
            cov[j] = (r[:, j, None] * d).T @ d / nk[j] + 1e-4 * np.eye(4)
    j0 = int(pi.argmax())
    m2 = logp(f.reshape(-1, 4).astype(np.float64), j0)[1].reshape(h, w)
    clases[m2 < 13.28] = ASFALTO
    clases[(m2 >= 13.28) & (m2 < 18.47)] = DESCONOCIDO
    clases[exg > config.SEG_EXG_VEGETACION] = VEGETACION
    claro = (m2 >= 18.47) & (lab[..., 0] > mu[j0][0] * 25 + 8) & (np.abs(lab[..., 1] - mu[j0][1] * 6) < 6)
    clases[claro] = CONCRETO
    clases = _clases_comunes(clases, exg, lab, nodata)
    return _cerrar(clases, pb, gsd_m)
