"""Expansión urbana con Sentinel-2 (puro, sin red) y tramos OSM que caen en ella. NO es medición.

Heurística (documentada en docs/research/expansion-ciudad.md): cambio espectral robusto entre dos compuestos
(brillo, NDVI, BSI, NDBI), sin verdor en el compuesto reciente, con densidad local y área mínima.
"""

from __future__ import annotations

import numpy as np
from scipy import ndimage as ndi
from shapely.geometry import LineString
from shapely.ops import substring

Z_MIN = 3.0
VENTANA_PX = 15  # 150 m
FRAC_MIN = 0.25
AREA_MIN_PX = 200  # 2 ha
NDVI_MAX_AHORA = 0.5
FRAC_TRAMO_MIN = 0.5
PASO_TRAMO_M = 50.0


def indices_cubo(c: np.ndarray) -> dict:
    """c: (5,H,W) bandas B02,B03,B04,B08,B11 en reflectancia 0-1."""
    e = 1e-6
    b2, b3, b4, b8, b11 = c
    a, b = b11 + b4, b8 + b2
    return {
        "brillo": (b2 + b3 + b4 + b8) / 4,
        "ndvi": (b8 - b4) / (b8 + b4 + e),
        "bsi": (a - b) / (a + b + e),
        "ndbi": (b11 - b8) / (b11 + b8 + e),
    }


def _z(x: np.ndarray) -> np.ndarray:
    v = x[np.isfinite(x)]
    med = np.median(v)
    sig = max(1.4826 * np.median(np.abs(v - med)), 1e-4)
    return (x - med) / sig


def puntaje_cambio(antes: np.ndarray, ahora: np.ndarray) -> np.ndarray:
    """Magnitud robusta del cambio (raíz de la suma de z² de Δ de los 4 índices); NaN donde falten datos."""
    ia, ib = indices_cubo(antes), indices_cubo(ahora)
    z2 = sum(_z(ib[k] - ia[k]) ** 2 for k in ("brillo", "ndvi", "bsi", "ndbi"))
    return np.sqrt(z2) / 2.0  # /2 ≈ z medio por índice


def zona_expansion(
    antes,
    ahora,
    z_min=Z_MIN,
    ventana_px=VENTANA_PX,
    frac_min=FRAC_MIN,
    area_min_px=AREA_MIN_PX,
    ndvi_max=NDVI_MAX_AHORA,
) -> np.ndarray:
    """Máscara de píxeles en zona de expansión (cambio fuerte, no verde hoy, denso, componente grande)."""
    p = puntaje_cambio(antes, ahora)
    nd = indices_cubo(ahora)["ndvi"]
    px = np.isfinite(p) & np.isfinite(nd) & (p > z_min) & (nd < ndvi_max)
    dens = ndi.uniform_filter(px.astype("float32"), size=ventana_px, mode="constant")
    m = ndi.binary_closing(dens > frac_min, iterations=2)
    lab, n = ndi.label(m)
    if n == 0:
        return m
    tam = ndi.sum(m, lab, index=np.arange(1, n + 1))
    return np.isin(lab, 1 + np.flatnonzero(tam >= area_min_px))


def en_mascara(x, y, mask: np.ndarray, x0: float, y1: float, res: float = 10.0) -> np.ndarray:
    c, r = ((np.asarray(x) - x0) / res).astype(int), ((y1 - np.asarray(y)) / res).astype(int)
    ok = (c >= 0) & (c < mask.shape[1]) & (r >= 0) & (r < mask.shape[0])
    out = np.zeros(len(c), bool)
    out[ok] = mask[r[ok], c[ok]]
    return out


def tramos_en_zona(linea: LineString, mask, x0, y1, paso=PASO_TRAMO_M, frac_min=FRAC_TRAMO_MIN):
    """Parte `linea` (UTM) en tramos de ~`paso` m. Devuelve [(tramo, frac_en_zona, en_zona)] para todos."""
    n = max(1, int(round(linea.length / paso)))
    cortes = np.linspace(0, linea.length, n + 1)
    out = []
    for a, b in zip(cortes[:-1], cortes[1:], strict=True):
        ss = np.arange(a + 2.5, b, 5.0) if b - a > 5 else np.array([(a + b) / 2])
        pts = [linea.interpolate(s) for s in ss]
        f = float(en_mascara([p.x for p in pts], [p.y for p in pts], mask, x0, y1).mean())
        out.append((substring(linea, a, b), f, f >= frac_min))
    return out
