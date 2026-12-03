"""Límite físico MDS (v7): sintético. Edificio a 10 m al norte del eje; asfalto llega a 14 m."""

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon, box
from shapely.strtree import STRtree

from platinus import limite_mds


class _Sup:
    def __init__(self, con_edificio=True):
        self.con = con_edificio

    def cubre(self, x, y):
        return True

    def mds_en(self, x, y):
        y = np.asarray(y, float)
        return np.where((y >= 10) & self.con, 8.0, 0.0)

    def mdt_en(self, x, y):
        return np.zeros(np.shape(x))


def _res():
    zona = box(0, -15, 100, 15)
    return {
        "directo": box(0, -7, 100, 14), "inferido_sombra": Polygon(), "inferido_vehiculo": Polygon(),
        "inferido_follaje": Polygon(), "excluido": Polygon(), "incierto": Polygon(),
        "zonas_via": {"a": zona}, "incierto_causas": [],
    }


VIAS = [("a", LineString([(0, 0), (100, 0)]), 15.0)]


def test_sin_mds_no_cambia():
    r = _res()
    antes = r["directo"].area
    limite_mds.aplicar(r, VIAS, recursos=(None, None))
    assert r["directo"].area == antes and not r["incierto_causas"]


def test_borde_pasa_de_edificio_va_a_incierto():
    r = _res()
    h = [box(0, 10, 100, 30)]
    limite_mds.aplicar(r, VIAS, recursos=(_Sup(), (STRtree(h), h)))
    assert r["directo"].bounds[3] <= 9.0 + 1e-6  # 10 − 1 m
    assert r["incierto"].area > 0 and r["incierto_causas"][0][0] == "limite_fisico_mds"
    # huella en y>=10: el tramo 9–10 es incierto, 10–14 excluido
    assert abs(r["excluido"].area - 100 * 4) < 1e-6
    assert shapely.area(r["directo"].union(r["incierto"]).union(r["excluido"])) == 100 * 21


def test_sin_huella_no_hay_edificio():  # definición: obstáculo alto solo cuenta sobre huella
    r = _res()
    limite_mds.aplicar(r, VIAS, recursos=(_Sup(), None))
    assert r["incierto"].is_empty and r["excluido"].is_empty


def test_lado_libre_censurado_no_restringe():
    r = _res()
    limite_mds.aplicar(r, VIAS, recursos=(_Sup(False), None))
    assert r["incierto"].is_empty
