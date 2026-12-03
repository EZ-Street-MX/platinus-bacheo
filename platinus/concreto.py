"""Detector de concreto por tramo en ortofoto 1 m (2010). Heurística apagada por omisión.

Concreto = más claro y menos saturado que el asfalto, textura uniforme y (si la resolución lo permite) juntas
transversales periódicas (3–6 m). Sin verdad de campo: se calibra con `surface=` de OSM como etiqueta débil
(scripts/concreto_calibracion.py) y solo se activa si la precisión en calles de evaluación es ≥ 0.7
(docs/research/concreto-hidraulico.md). Ver config.CONCRETO_MODO.
"""

from __future__ import annotations

import numpy as np

from . import config

CARACTERISTICAS = ("v_med", "s_med", "rb_med", "mad_v", "junta", "n_px")


def muestrear_banda(
    img: np.ndarray,
    origen: tuple[float, float],
    gsd_m: float,
    linea,
    semi_ancho_m: float,
    paso_m: float = 0.5,
):
    """Muestras RGB (N,3) y perfil longitudinal de brillo a lo largo de `linea` (UTM) dentro de ±semi_ancho_m.

    `img` (H,W,3) uint8 con esquina superior izquierda en `origen` (x, y). Devuelve (px (N,3), perfil (L,)).
    """
    largo = linea.length
    ss = np.arange(0.0, largo, paso_m)
    if len(ss) < 4:
        return np.zeros((0, 3)), np.zeros(0)
    pts = np.array([linea.interpolate(s).coords[0] for s in ss])
    tan = np.gradient(pts, axis=0)
    nrm = np.linalg.norm(tan, axis=1, keepdims=True)
    tan = tan / np.maximum(nrm, 1e-9)
    normal = np.column_stack([-tan[:, 1], tan[:, 0]])
    offs = np.arange(-semi_ancho_m, semi_ancho_m + 1e-9, 1.0)
    h, w = img.shape[:2]
    perfil = np.full(len(ss), np.nan)
    muestras = []
    for i in range(len(ss)):
        xy = pts[i] + offs[:, None] * normal[i]
        cols = np.floor((xy[:, 0] - origen[0]) / gsd_m).astype(int)
        filas = np.floor((origen[1] - xy[:, 1]) / gsd_m).astype(int)
        ok = (cols >= 0) & (cols < w) & (filas >= 0) & (filas < h)
        if not ok.any():
            continue
        p = img[filas[ok], cols[ok], :3].astype(np.float32) / 255.0
        muestras.append(p)
        perfil[i] = float(p.max(-1).mean())
    px = np.concatenate(muestras) if muestras else np.zeros((0, 3))
    return px, perfil


def energia_juntas(
    perfil: np.ndarray, paso_m: float = 0.5, periodo_m: tuple[float, float] = (3.0, 6.0)
) -> float:
    """Fracción de energía espectral (perfil sin tendencia) con periodo en `periodo_m`; NaN si corto."""
    p = perfil[np.isfinite(perfil)]
    if len(p) < int(30 / paso_m):
        return float("nan")
    k = int(round(12 / paso_m)) | 1
    tend = np.convolve(p, np.ones(k) / k, mode="same")
    r = (p - tend)[k // 2 : -(k // 2)]
    if len(r) < 16 or r.std() < 1e-6:
        return float("nan")
    esp = np.abs(np.fft.rfft(r * np.hanning(len(r)))) ** 2
    fr = np.fft.rfftfreq(len(r), d=paso_m)
    banda = (fr >= 1 / periodo_m[1]) & (fr <= 1 / periodo_m[0])
    tot = esp[fr > 0].sum()
    return float(esp[banda].sum() / tot) if tot > 0 else float("nan")


def caracteristicas(px: np.ndarray, perfil: np.ndarray, paso_m: float = 0.5) -> dict | None:
    """Rasgos de un tramo (None si hay pocos píxeles). Sombras y vegetación se descartan."""
    if len(px) < 30:
        return None
    v = px.max(-1)
    mn = px.min(-1)
    s = np.where(v > 0, (v - mn) / np.maximum(v, 1e-6), 0.0)
    exg = 2 * px[:, 1] - px[:, 0] - px[:, 2]
    ok = (v > 0.15) & (exg < 0.05)
    if ok.sum() < 30:
        return None
    v, s, rb = v[ok], s[ok], (px[ok, 0] - px[ok, 2])
    return {
        "v_med": float(np.median(v)),
        "s_med": float(np.median(s)),
        "rb_med": float(np.median(rb)),
        "mad_v": float(1.4826 * np.median(np.abs(v - np.median(v)))),
        "junta": energia_juntas(perfil, paso_m),
        "n_px": int(ok.sum()),
    }


def vector(c: dict) -> np.ndarray:
    j = c["junta"]
    return np.array([c["v_med"], c["s_med"], c["rb_med"], c["mad_v"], 0.0 if j != j else j])


def puntuar(c: dict, modelo: dict) -> float:
    """Probabilidad de concreto (regresión logística estandarizada, `modelo` = {mu, sd, w, b})."""
    z = (vector(c) - np.array(modelo["mu"])) / np.array(modelo["sd"])
    return float(1 / (1 + np.exp(-(float(z @ np.array(modelo["w"])) + modelo["b"]))))


def es_concreto(c: dict | None, modelo: dict | None) -> tuple[bool, float]:
    """(decisión, puntaje). Sin modelo calibrado o con modo apagado nunca decide concreto."""
    if c is None or modelo is None or not getattr(config, "CONCRETO_MODO", False):
        return False, 0.0
    p = puntuar(c, modelo)
    return p >= modelo.get("umbral", 0.5), p
