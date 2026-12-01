"""Ancho de calzada medido por transectos (geometría pura, sin ráster)."""

import pytest
from shapely.geometry import LineString, box

from platinus import calzada, corridor, medicion

from .sintetico import X0, Y0, fetch_falso

GSD = 0.1
L = 300.0
EJE = LineString([(X0, Y0), (X0 + L, Y0)])
VIAS = [(1, EJE, 20.0)]


def _vial():
    return box(X0, Y0 - 6, X0 + L, Y0 + 6)  # 12 m de ancho


def test_estacionamiento_lateral_corto_es_contiguo():
    estac = box(X0 + 100, Y0 + 6, X0 + 130, Y0 + 16)  # 30 m de largo, 10 m de fondo
    asf, cont, res = calzada.medir_calzada(_vial().union(estac), VIAS, GSD)
    assert asf.area == pytest.approx(12 * L, rel=0.01)
    # el tope local es mediana + 1 m: 1 m de fondo del estacionamiento queda en la calzada
    assert cont.area == pytest.approx(estac.area - 30 * 1.0, rel=0.05)
    assert cont.intersects(estac.buffer(-1))
    assert res[0]["mediana_m"] == pytest.approx(12.0, abs=0.3)
    assert "imagen" in res[0]["fuente"]


def test_carril_de_giro_largo_se_conserva():
    giro = box(X0 + 100, Y0 + 6, X0 + 180, Y0 + 15)  # 80 m, ensancha a 15 m por ese lado
    asf, cont, _ = calzada.medir_calzada(_vial().union(giro), VIAS, GSD)
    assert asf.area >= (12 * L + giro.area) * 0.97
    assert cont.area < giro.area * 0.1


def test_calzada_sin_contiguos_no_cambia():
    asf, cont, res = calzada.medir_calzada(_vial(), VIAS, GSD)
    assert asf.area == pytest.approx(12 * L, rel=0.01)
    assert cont.is_empty
    assert res[0]["p10_m"] == pytest.approx(12.0, abs=0.3)


def test_huecos_cortos_no_cortan_el_ancho():
    base = _vial().difference(box(X0 + 50, Y0 + 2, X0 + 52, Y0 + 2.4))  # auto/marca de 0.4 m
    asf, cont, _ = calzada.medir_calzada(base, VIAS, GSD)
    assert asf.area == pytest.approx(base.area, rel=0.01)


def test_cota_usa_ancho_osm_mas_margen():
    c = corridor.identificar("Bulevar Prueba", fetch=fetch_falso)
    cotas = medicion.cotas_calzada(c)
    assert all(cota == pytest.approx(7 / 2 + 8.0) for _, _, cota in cotas)
    assert medicion.envolvente_calzada(c).contains(c.vias[0].linea.interpolate(500).buffer(3.4))
