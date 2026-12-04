import numpy as np
import pytest

from platinus.metricas import medir_mascaras


def test_franjas_desplazadas_y_superficies_iguales():
    a = np.zeros((9, 10), bool)
    b = a.copy()
    a[:, 2:6] = True
    b[:, 3:7] = True
    m = medir_mascaras(a, b)
    assert m["boundary_iou"] == pytest.approx(3 / 5)
    assert m["error_absoluto_area_pct"] == 0.0
    assert medir_mascaras(a, b, radio_px=1)["boundary_iou"] == 0.0


def test_cuadrado_y_referencia_vacia():
    a = np.zeros((9, 9), bool)
    a[2:7, 2:7] = True
    b = np.zeros_like(a)
    b[2:7, 2:6] = True
    assert medir_mascaras(b, a)["error_absoluto_area_pct"] == 20.0
    assert medir_mascaras(a, a)["boundary_iou"] == 1.0
    assert medir_mascaras(a, np.zeros_like(a))["error_absoluto_area_pct"] is None


def test_limite_sin_datos_no_crea_borde():
    a = np.ones((7, 7), bool)
    valida = a.copy()
    valida[:, :3] = False
    assert medir_mascaras(a, a, valida=valida)["boundary_iou"] is None
