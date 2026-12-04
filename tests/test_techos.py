"""Rechazo de techos: solo datos sintéticos (no mide precisión real)."""

import numpy as np
from rasterio.transform import from_origin
from shapely.geometry import box
from shapely.strtree import STRtree

from platinus import config, techos
from platinus.segmentacion import ASFALTO, DESCONOCIDO, OTRO


def _escena():
    prior = np.zeros((100, 100), bool)
    prior[48:52, :] = True
    asf = np.zeros_like(prior)
    asf[40:60, :] = True  # calle de 20 px
    return prior, asf


def test_geometrico_no_toca_calle_continua(monkeypatch):
    monkeypatch.setattr(config, "TECHOS_DIST_MAX_M", 14.0)
    prior, asf = _escena()
    assert not techos.rechazar_geometrico(asf, prior, 1.0).any()


def test_geometrico_rechaza_lobulo_rectangular_y_lejano():
    prior, asf = _escena()
    asf[30:40, 20:35] = True  # techo compacto pegado a la calle (lóbulo lateral 10x15)
    asf[85:95, 5:60] = True  # lejos del prior
    rech = techos.rechazar_geometrico(asf, prior, 1.0)
    assert rech[32:38, 22:33].all()
    assert rech[85:95, 5:60].all()
    assert not rech[40:60, :].any()


def test_geometrico_conserva_ensanche_alargado():
    prior, asf = _escena()
    asf[34:40, 10:90] = True  # franja lateral larga 6x80 (carril adicional): alargada
    assert not techos.rechazar_geometrico(asf, prior, 1.0)[34:40, 10:90].any()


def test_mascara_huellas_y_aplicar(monkeypatch):
    geos = [box(10, 10, 30, 30)]
    monkeypatch.setitem(techos._CACHE, "h", (geos, STRtree(geos)))
    tr = from_origin(0, 100, 1.0, 1.0)  # y 0..100
    m = techos.mascara_huellas(tr, (100, 100))
    assert m[100 - 30 : 100 - 10, 10:30].all() and m.sum() == 400
    clases = np.full((100, 100), ASFALTO, np.uint8)
    prior = np.zeros((100, 100), bool)
    prior[0:5, :] = True
    out, n_osm, _ = techos.aplicar(clases, prior, 1.0, m, modo="osm")
    assert n_osm == 400 and (out == OTRO).sum() == 400


def test_aplicar_apagado_y_sin_huellas():
    clases = np.full((20, 20), ASFALTO, np.uint8)
    prior = np.zeros((20, 20), bool)
    prior[:, :3] = True
    out, a, b = techos.aplicar(clases.copy(), prior, 1.0, None, modo="")
    assert (out == ASFALTO).all() and a == b == 0
    out, a, _ = techos.aplicar(clases.copy(), prior, 1.0, None, modo="osm")  # sin huellas: no inventa
    assert (out == ASFALTO).all() and a == 0


def test_geom_marca_incierto(monkeypatch):
    prior, asf = _escena()
    clases = np.where(asf, ASFALTO, OTRO).astype(np.uint8)
    clases[85:95, 5:60] = ASFALTO
    out, _, n = techos.aplicar(clases, prior, 1.0, None, modo="geom")
    assert n > 0 and (out[85:95, 5:60] == DESCONOCIDO).all()
