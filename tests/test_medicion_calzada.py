"""Envolvente de calzada y corte de cuellos (geometría pura, sin ráster)."""

import pytest
from shapely.geometry import LineString, box

from platinus import corridor, medicion

from .sintetico import X0, Y0, fetch_falso

GSD = 0.5


def _prior():
    return LineString([(X0, Y0), (X0 + 200, Y0)]).buffer(6)


def test_estacionamiento_unido_por_acceso_estrecho_es_contiguo():
    calzada = box(X0, Y0 - 3.5, X0 + 200, Y0 + 3.5)  # 1400 m²
    acceso = box(X0 + 90, Y0 + 3.5, X0 + 92.5, Y0 + 8)  # 2.5 m de ancho, dentro de la envolvente
    estac = box(X0 + 70, Y0 + 8, X0 + 120, Y0 + 40)  # fuera de la envolvente
    envolvente = LineString([(X0, Y0), (X0 + 200, Y0)]).buffer(10)
    asf, cont = medicion.separar_calzada(calzada.union(acceso).union(estac), envolvente, _prior(), GSD)
    assert asf.area == pytest.approx(1400, rel=0.02)
    assert cont.area == pytest.approx(estac.area + acceso.area, rel=0.05)
    assert cont.intersects(estac.buffer(-1))
    assert not asf.intersects(estac.buffer(-1))


def test_estacionamiento_dentro_de_envolvente_con_cuello_se_corta():
    calzada = box(X0, Y0 - 3.5, X0 + 200, Y0 + 3.5)
    acceso = box(X0 + 90, Y0 + 3.5, X0 + 92.5, Y0 + 9)
    patio = box(X0 + 80, Y0 + 9, X0 + 105, Y0 + 20)  # ancho > cuello
    envolvente = LineString([(X0, Y0), (X0 + 200, Y0)]).buffer(20)
    asf, cont = medicion.separar_calzada(calzada.union(acceso).union(patio), envolvente, _prior(), GSD)
    assert asf.area == pytest.approx(1400 + 6.25 + 8.75, rel=0.02)
    assert cont.area == pytest.approx(patio.area, rel=0.05)


def test_calzada_sin_contiguos_no_cambia():
    calzada = box(X0, Y0 - 3.5, X0 + 200, Y0 + 3.5)
    envolvente = LineString([(X0, Y0), (X0 + 200, Y0)]).buffer(10)
    asf, cont = medicion.separar_calzada(calzada, envolvente, _prior(), GSD)
    assert asf.area == pytest.approx(calzada.area, rel=0.01)
    assert cont.is_empty


def test_envolvente_usa_ancho_maximo_mas_margen():
    c = corridor.identificar("Bulevar Prueba", fetch=fetch_falso)
    env = medicion.envolvente_calzada(c)
    # width=7 -> semiancho (7 + 3.5)/2 = 5.25 m; la calzada nominal (3.5 m) cabe completa
    assert env.contains(c.vias[0].linea.interpolate(500).buffer(3.4))
    assert env.bounds[3] - env.bounds[1] < 20 + 2 * 5.25 + 1
