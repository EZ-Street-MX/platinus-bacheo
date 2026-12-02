"""Co-registro eje OSM <-> imagen (sintético: eje desplazado 5 m se recupera; sin pavimento no se mueve)."""

import numpy as np
from shapely.geometry import LineString

from platinus import coreg_eje as ce


def _lector(y_calzada=100.0, ancho=10.0, con_calzada=True):
    """Imagen analítica: suelo con calzada horizontal en y_calzada; respeta el transform pedido."""

    def leer(_ruta, tr, w, h):
        y = tr.f + tr.e * (np.arange(h) + 0.5)
        rgb = np.empty((3, h, w), np.float32)
        rgb[:] = np.array([175, 150, 115])[:, None, None]
        if con_calzada:
            rgb[:, np.abs(y - y_calzada) < ancho / 2, :] = np.array([70, 72, 75])[:, None, None]
        rgb += np.random.default_rng(0).normal(0, 1.5, rgb.shape)
        return np.clip(rgb, 1, 255), np.ones((h, w), bool)

    return leer


def _alinear(eje_y, **kw):
    eje = LineString([(20, eje_y), (380, eje_y)])
    prior = eje.buffer(5.5, cap_style="flat")
    return ce.alinear_prior([eje], prior, "x.tif", 1.0, leer=_lector(**kw)), prior


def test_recupera_eje_desplazado_5m():
    (nuevo, info), prior = _alinear(95.0)  # eje OSM 5 m al sur de la calzada real (y=100)
    assert any(i["movido"] for i in info)
    cy = nuevo.intersection(prior.buffer(20)).centroid.y
    assert abs(cy - 100.0) < 1.0


def test_eje_correcto_no_se_mueve():
    (nuevo, info), prior = _alinear(100.0)
    assert not any(i["movido"] for i in info)
    assert nuevo.equals(prior)


def test_sin_pavimento_no_mueve():
    (nuevo, info), prior = _alinear(95.0, con_calzada=False)
    assert not any(i["movido"] for i in info) and nuevo.equals(prior)


def test_error_de_lectura_devuelve_prior():
    eje = LineString([(20, 95), (380, 95)])
    prior = eje.buffer(5.5)

    def mal(*_a):
        raise OSError("sin imagen")

    nuevo, info = ce.alinear_prior([eje], prior, "x.tif", 1.0, leer=mal)
    assert nuevo is prior and not info[0]["movido"]
