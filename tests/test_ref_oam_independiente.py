"""Código de la referencia independiente (solo lógica pura, sintética: no mide precisión)."""

import numpy as np
from rasterio.transform import from_origin

from scripts.ref_oam_independiente import a_geojson, fusionar


def _mascaras():
    a = np.zeros((100, 100), bool)
    b = np.zeros((100, 100), bool)
    a[10:60, 10:60] = True  # A
    b[30:80, 30:80] = True  # B
    return a, b


def test_fusionar_acuerdo_desacuerdo_y_nodata():
    a, b = _mascaras()
    valido = np.ones((100, 100), bool)
    valido[:, 95:] = False
    c = fusionar(a, b, valido, min_m2=0.0)
    assert (c[30:60, 30:60] == 2).all()  # A y B
    assert c[15, 15] == 1 and c[70, 70] == 1  # uno solo
    assert c[5, 5] == 0 and (c[:, 95:] == 255).all()


def test_fusionar_descarta_manchas_chicas():
    a = np.zeros((50, 50), bool)
    a[5, 5] = True  # 1 px = 0.09 m2
    c = fusionar(a, a, np.ones((50, 50), bool), min_m2=1.0)
    assert (c == 0).all()


def test_geojson_4326_con_clases():
    a, b = _mascaras()
    c = fusionar(a, b, np.ones((100, 100), bool), min_m2=0.0)
    fc = a_geojson(c, from_origin(504300, 3212000, 0.3, 0.3))
    clases = {f["properties"]["clase"] for f in fc["features"]}
    assert clases == {"no_calzada", "dudosa", "calzada_segura"}
    lon, lat = fc["features"][0]["geometry"]["coordinates"][0][0][:2]
    assert -111 < lon < -110.9 and 29 < lat < 29.1
