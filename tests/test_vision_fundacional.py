"""vision_fundacional: geometría/ajuste/consenso sintéticos. NO descarga ni carga pesos (sin torch)."""

import sys

import numpy as np

from platinus import config
from platinus import vision_fundacional as vf
from platinus.segmentacion import ASFALTO, DESCONOCIDO, OTRO, VEGETACION


def _escena(desfase=7, contraste=True):
    rng = np.random.default_rng(0)
    img = np.full((120, 120, 3), (160, 140, 110), np.float32)  # suelo
    if contraste:
        img[:, 60 + desfase - 3 : 60 + desfase + 3] = (60, 62, 66)  # pavimento oscuro, 6 px
    img += rng.normal(0, 2, img.shape)
    prior = np.zeros((120, 120), np.uint8)
    prior[:, 56:64] = 1  # eje OSM desfasado del pavimento
    return np.clip(img, 1, 255).astype(np.uint8), prior


def test_apagado_por_defecto_y_sin_imports_pesados():
    assert config.FUND_ACTIVO is False and vf.activo() is False
    assert "torch" not in sys.modules and "transformers" not in sys.modules


def test_ajuste_lateral_encuentra_pavimento():
    img, prior = _escena(desfase=7)
    T = vf.ajustar_tramos(img, prior, 1.0)
    assert T
    for t in T:  # eje desplazado (x + k*nx) al centro del pavimento (cols 64-69)
        assert abs(t["x"] + t["k"] * -t["dy"] - 66.5) <= 1.0 and t["contraste"] > 50


def test_sin_contraste_no_hay_nucleo_ni_prompts():
    img, prior = _escena(contraste=False)
    T = vf.ajustar_tramos(img, prior, 1.0)
    assert all(t["contraste"] < config.FUND_CONTRASTE_MIN for t in T)
    assert not vf.nucleo_ajustado(T, prior.shape).any()
    assert vf.grupos_prompts(T, prior.shape, 1.0)[0] == []


def test_nucleo_y_prompts_sobre_el_pavimento():
    img, prior = _escena(desfase=7)
    T = vf.ajustar_tramos(img, prior, 1.0)
    nuc = vf.nucleo_ajustado(T, prior.shape, 3.0)
    cols = np.nonzero(nuc.any(0))[0]
    assert cols.min() >= 62 and cols.max() <= 71
    G, idx = vf.grupos_prompts(T, prior.shape, 1.0)
    assert G and all(sum(q[2] for q in g) == 3 and len(g) == 5 for g in G)
    assert all(62 <= q[0] <= 71 for g in G for q in g if q[2] == 1)


def test_mahalanobis_nucleo_separa_pavimento_de_suelo():
    img, prior = _escena(desfase=7)
    nuc = np.zeros(prior.shape, bool)
    nuc[:, 65:69] = True
    m2 = vf._mahalanobis_nucleo(img, nuc)
    assert (m2[:, 64:70] < config.FUND_CHI2_ASFALTO).mean() > 0.9
    assert (m2[:, :40] > 2 * config.FUND_CHI2_ASFALTO).all()


def test_combinar_es_conservador():
    sam = np.array([[ASFALTO, ASFALTO, OTRO, DESCONOCIDO, VEGETACION]], np.uint8)
    din = np.array([[ASFALTO, OTRO, ASFALTO, OTRO, VEGETACION]], np.uint8)
    c = vf.combinar(sam, din)
    assert list(c[0]) == [ASFALTO, DESCONOCIDO, DESCONOCIDO, DESCONOCIDO, VEGETACION]


def test_tramos_prior_vacio():
    assert vf.tramos_prior(np.zeros((50, 50), np.uint8)) == []
