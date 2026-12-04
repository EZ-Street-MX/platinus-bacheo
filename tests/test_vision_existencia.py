"""Prueba de existencia de la vía en imagen (sintético): vía visible no se marca; monte sí; sin datos no."""

import numpy as np
from rasterio.transform import from_origin
from shapely.geometry import LineString

from platinus import vision_existencia as ve

TR = from_origin(0.0, 100.0, 1.0, 1.0)
EJE = LineString([(10, 50), (190, 50)])


def _lector(escena):
    def leer(_r, tr, w, h):
        y = tr.f + tr.e * (np.arange(h) + 0.5)
        rng = np.random.default_rng(0)
        rgb = np.empty((3, h, w), np.float32)
        if escena == "monte":
            rgb[:] = np.array([85, 105, 70])[:, None, None]
        else:
            rgb[:] = np.array([175, 150, 115])[:, None, None]
            rgb[:, np.abs(y - 50) < 4.5, :] = np.array([70, 72, 75])[:, None, None]
        rgb += rng.normal(0, 2, rgb.shape)
        return np.clip(rgb, 1, 255), np.ones((h, w), bool)

    return leer


def test_via_visible_no_se_marca():
    assert ve.tramos_no_visibles([(EJE, 8.0)], "x", 1.0, leer=_lector("via")) == []


def test_monte_se_marca_como_no_visible():
    r = ve.tramos_no_visibles([(EJE, 8.0)], "x", 1.0, leer=_lector("monte"))
    assert len(r) >= 4 and all(g.area > 100 for g in r)


def test_sin_datos_o_error_no_marca():
    def mal(*_a):
        raise OSError

    assert ve.tramos_no_visibles([(EJE, 8.0)], "x", 1.0, leer=mal) == []
    assert not ve.no_visible(None)


def test_suelo_desnudo_sin_via_con_contraste_no_se_marca():
    # contraste claro entre banda y laterales (p. ej. terracería): ante duda, visible
    e = {"contraste_v": 0.1, "contraste_rb": 0.05, "veg_banda": 0.0, "pav_banda": 0.1, "borde": 2.0}
    assert not ve.no_visible(e)
