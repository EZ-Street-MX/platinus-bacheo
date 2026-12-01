import numpy as np
import pytest
from rasterio.transform import from_origin
from shapely.geometry import box

from platinus import vectorizar

GSD = 0.5
T = from_origin(500_000.0, 3_220_100.0, GSD, GSD)


def _mascara():
    m = np.zeros((200, 400), np.uint8)
    m[20:34, 10:300] = 1  # 7 m x 145 m
    m[100:140, 50:90] = 3  # 20 x 20 m
    return m


def test_areas_analiticas():
    p = vectorizar.a_poligonos(_mascara(), T, gsd_m=GSD)
    a = vectorizar.area_por_clase(p)
    assert a[1] == pytest.approx(7 * 145)
    assert a[3] == pytest.approx(400)
    assert p[1].is_valid


def test_astillas_y_error_de_perimetro():
    m = _mascara()
    m[150, 200] = 1  # 0.25 m2 aislado
    # círculo: error de área <= perímetro x GSD
    yy, xx = np.mgrid[:200, :400]
    m[(yy - 100) ** 2 + (xx - 300) ** 2 <= 40**2] = 2
    p = vectorizar.a_poligonos(m, T, gsd_m=GSD)
    assert p[1].area == pytest.approx(7 * 145)  # sin astilla
    exacto = np.pi * 20**2
    assert abs(p[2].area - exacto) <= p[2].length * GSD
    assert p[2].is_valid


def test_deduplicar_cruce_en_x():
    h = box(0, 0, 100, 10)
    v = box(45, -45, 55, 55)  # cruce 10x10
    (a, b), comp = vectorizar.deduplicar([{1: h}, {1: v}])
    assert a[1].area == pytest.approx(1000) and b[1].area == pytest.approx(1000 - 100)
    assert comp == [0.0, pytest.approx(100)]
    assert a[1].union(b[1]).area == pytest.approx(h.union(v).area)  # sin doble conteo
    assert a[1].intersection(b[1]).area == pytest.approx(0, abs=1e-9)


def test_geojson_wgs84():
    p = vectorizar.a_poligonos(_mascara(), T, gsd_m=GSD)
    g = vectorizar.a_geojson(p, 1)
    assert g["type"] == "Polygon" and -115 < g["coordinates"][0][0][0] < -110
    assert vectorizar.a_geojson(p, 6) is None
