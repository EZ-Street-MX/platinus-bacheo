"""Prueba de existencia de la vía en la imagen, independiente del clasificador (por tramo de 25-50 m).

Compara la banda de calzada contra franjas laterales con estadística cruda de color: contraste de V y r-b,
fracción de vegetación
(ExG), fracción de píxeles "tipo pavimento" (poco saturados, no verdes ni sombra) y borde
transversal medio en los límites de la banda. Un tramo es "no visible" solo si TODAS las señales coinciden
(sin contraste, sin bordes y banda no pavimento o vegetada); ante la menor duda, se considera visible.
"""

from __future__ import annotations

import numpy as np
from rasterio.features import rasterize
from rasterio.transform import from_origin

from . import area, config

MOTIVO = "vía no visible en imagen 2010 (posible obra posterior)"


def estadisticas(rgb: np.ndarray, banda: np.ndarray, lateral: np.ndarray, borde: np.ndarray) -> dict | None:
    """rgb (3,H,W) 0-255; máscaras bool (H,W). None si no hay píxeles suficientes."""
    if banda.sum() < config.EXIST_MIN_PX or lateral.sum() < config.EXIST_MIN_PX:
        return None
    a = np.moveaxis(rgb, 0, -1) / 255.0
    v = a.max(-1)
    mn = a.min(-1)
    sat = np.where(v > 0, (v - mn) / np.maximum(v, 1e-6), 0)
    rb = a[..., 0] - a[..., 2]
    exg = (2 * a[..., 1] - a[..., 0] - a[..., 2]) / np.maximum(a.sum(-1), 1e-6)
    gy, gx = np.gradient(v)
    grad = np.hypot(gx, gy)
    pav = (sat < config.SEG_S_MAX_PAVIMENTO) & (exg < config.SEG_EXG_VEG_TEXTURA) & (v >= config.SEG_V_SOMBRA)
    return {
        "contraste_v": float(abs(np.median(v[banda]) - np.median(v[lateral]))),
        "contraste_rb": float(abs(np.median(rb[banda]) - np.median(rb[lateral]))),
        "veg_banda": float((exg[banda] > config.SEG_EXG_VEG_TEXTURA).mean()),
        "pav_banda": float(pav[banda].mean()),
        "borde": float(grad[borde].mean() / max(grad[lateral].mean(), 1e-6)),
    }


def no_visible(e: dict | None) -> bool:
    """Conservador: sin estadística -> visible (no mover)."""
    if e is None:
        return False
    sin_contraste = (
        e["contraste_v"] < config.EXIST_CONTRASTE_V_MAX and e["contraste_rb"] < config.EXIST_CONTRASTE_RB_MAX
    )
    sin_borde = e["borde"] < config.EXIST_BORDE_MAX
    no_pavimento = e["pav_banda"] < config.EXIST_PAV_MIN or e["veg_banda"] > config.EXIST_VEG_MAX
    return bool(sin_contraste and sin_borde and no_pavimento)


def tramo_stats(eje, semiancho_m: float, rgb, valida, transform) -> dict | None:
    sh = (rgb.shape[1], rgb.shape[2])
    banda = eje.buffer(semiancho_m, cap_style="flat")
    lat = eje.buffer(semiancho_m + config.EXIST_LATERAL_M, cap_style="flat").difference(
        eje.buffer(semiancho_m + 1.0, cap_style="flat")
    )
    borde = eje.buffer(semiancho_m + 1.0, cap_style="flat").difference(
        eje.buffer(max(semiancho_m - 1.0, 0.1), cap_style="flat")
    )
    m = [rasterize([(g, 1)], out_shape=sh, transform=transform) > 0 for g in (banda, lat, borde)]
    return estadisticas(rgb, m[0] & valida, m[1] & valida, m[2] & valida)


def tramos_no_visibles(vias, ruta_imagen, gsd_m: float | None = None, leer=None) -> list:
    """vias: [(LineString UTM, ancho_nominal_m)] -> polígonos (banda de calzada) de tramos sin vía visible."""
    from . import raster

    leer = leer or raster.leer_grilla_utm
    g = gsd_m or 1.0
    salida = []
    try:
        for linea, ancho in vias:
            for bloque in area.cortar(linea, 500.0):
                tramos = area.cortar(bloque, config.EXIST_TRAMO_M)
                w0, s0, e0, n0 = bloque.buffer(ancho / 2 + config.EXIST_LATERAL_M + 2).bounds
                nx, ny = int(np.ceil((e0 - w0) / g)), int(np.ceil((n0 - s0) / g))
                if nx * ny > 4_000_000:
                    continue
                tr = from_origin(w0, n0, g, g)
                rgb, cob = leer(ruta_imagen, tr, nx, ny)
                valida = cob & (rgb.sum(0) > 0)
                for t in tramos:
                    if no_visible(tramo_stats(t, ancho / 2, rgb, valida, tr)):
                        salida.append(area.buffer_linea(t, ancho))
    except Exception:  # noqa: BLE001 - prueba opcional: sin ella, no se mueve nada
        return []
    return salida
