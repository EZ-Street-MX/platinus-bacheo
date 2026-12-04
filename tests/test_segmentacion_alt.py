"""Segmentadores alternativos del banco de visión (sintético: verifica mecánica, no precisión real)."""

import numpy as np
import pytest

from platinus.segmentacion import ASFALTO, VEGETACION
from platinus.vision_alt import gmm_lab, kmeans_lab, rgb_a_lab


def _escena():
    rng = np.random.default_rng(1)
    img = np.empty((120, 120, 3), np.float32)
    img[:] = (170, 140, 105)  # suelo
    img[40:80, :] = (70, 72, 75)  # calzada
    img[:, :15] = (40, 120, 40)  # vegetación
    img += rng.normal(0, 2, img.shape)
    prior = np.zeros((120, 120), np.uint8)
    prior[55:65, 20:] = 1
    return np.clip(img, 1, 255).astype(np.uint8), prior


def test_lab_blanco_y_negro():
    lab = rgb_a_lab(np.array([[[1.0, 1.0, 1.0], [0.0, 0.0, 0.0]]], np.float32))
    assert lab[0, 0, 0] == pytest.approx(100, abs=0.5) and lab[0, 1, 0] == pytest.approx(0, abs=0.5)


@pytest.mark.parametrize("f", [kmeans_lab, gmm_lab])
def test_alternativas_asfalto_y_vegetacion(f):
    img, prior = _escena()
    c = f(img, prior, 1.0)
    calzada = c[45:75, 30:110]
    assert (calzada == ASFALTO).mean() > 0.9
    assert (c[:, :15] == ASFALTO).mean() < 0.05
    assert (c[100:, 30:] == ASFALTO).sum() == 0  # suelo fuera de calzada nunca asfalto
    assert (c[50:70, :10] == VEGETACION).mean() > 0.5
