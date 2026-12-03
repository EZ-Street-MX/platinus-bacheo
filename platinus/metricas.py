"""Métricas de máscaras de asfalto en una cuadrícula común."""

import numpy as np


def _erosion(mascara, radio):
    base = np.pad(mascara, radio, mode="edge")
    ancho = 2 * radio + 1
    return np.lib.stride_tricks.sliding_window_view(base, (ancho, ancho)).all(axis=(-1, -2))


def medir_mascaras(predicha, referencia, *, radio_px=2, valida=None):
    """Compara dos máscaras booleanas 2D; métricas sin denominador se devuelven como None."""
    predicha = np.asarray(predicha, dtype=bool)
    referencia = np.asarray(referencia, dtype=bool)
    if predicha.shape != referencia.shape or predicha.ndim != 2 or radio_px < 1:
        raise ValueError("Se requieren máscaras 2D de igual tamaño y un radio positivo")
    a = predicha & ~_erosion(predicha, radio_px)
    b = referencia & ~_erosion(referencia, radio_px)
    if valida is not None:
        valida = np.asarray(valida, dtype=bool)
        if valida.shape != referencia.shape:
            raise ValueError("La máscara de validez debe tener el mismo tamaño")
        interior = _erosion(valida, radio_px)
        a &= interior
        b &= interior
        predicha, referencia = predicha & valida, referencia & valida
    interseccion = int(np.count_nonzero(a & b))
    union = int(np.count_nonzero(a | b))
    area_ref = int(np.count_nonzero(referencia))
    diferencia = abs(int(np.count_nonzero(predicha)) - area_ref)
    return {
        "boundary_iou": interseccion / union if union else None,
        "interseccion_borde_px": interseccion,
        "union_borde_px": union,
        "error_absoluto_area_pct": 100 * diferencia / area_ref if area_ref else None,
    }
