"""Reconstrucción contextual (contexto.reconstruir / detectar_sombra) con escenas sintéticas mínimas."""

import numpy as np
import pytest
from shapely.geometry import LineString, Point, box

from platinus import contexto
from platinus.segmentacion import ASFALTO, OTRO

from .sintetico import X0, Y0

L = 400.0
GSD = 0.1


def _escena(road, ejes, *, ocultos=(), sombra=None, follaje=None, nopav=None):
    """road: calzada real; ocultos: partes no visibles; el fondo 'otro' rodea la calzada."""
    visible = road
    for o in ocultos:
        visible = visible.difference(o)
    fondo = box(X0 - 50, Y0 - 150, X0 + L + 50, Y0 + 150).difference(road)
    otro = fondo.difference(follaje or Point())
    ev = {"sombra": sombra, "follaje": follaje, "nopavimento": nopav, "otro": otro}
    vias = [(i + 1, e, 20.0) for i, e in enumerate(ejes)]
    return contexto.reconstruir(visible, vias, GSD, ev)


def _recta():
    return LineString([(X0, Y0), (X0 + L, Y0)]), box(X0, Y0 - 6, X0 + L, Y0 + 6)


@pytest.mark.parametrize("largo", [8.0, 30.0])
def test_sombra_a_todo_el_ancho_se_infiere(largo):
    eje, road = _recta()
    sombra = box(X0 + 150, Y0 - 9, X0 + 150 + largo, Y0 + 9)  # cubre calzada y parte de la banqueta
    r = _escena(road, [eje], ocultos=[sombra], sombra=sombra)
    esperado = largo * 12
    assert r["inferido_sombra"].area == pytest.approx(esperado, rel=0.1)
    assert r["directo"].area + r["inferido_sombra"].area == pytest.approx(12 * L, rel=0.02)
    assert r["incierto"].area < 0.02 * 12 * L


def test_arbol_sobre_calzada_se_infiere_sin_salirse_del_borde():
    eje, road = _recta()
    arbol = Point(X0 + 200, Y0 + 3).buffer(6.0)  # copa que sobresale de la calzada
    r = _escena(road, [eje], ocultos=[arbol], follaje=arbol)
    assert r["inferido_follaje"].area == pytest.approx(arbol.intersection(road).area, rel=0.1)
    assert r["inferido_follaje"].difference(road.buffer(0.3)).area < 5.0


def test_vehiculo_se_infiere():
    eje, road = _recta()
    auto = box(X0 + 100, Y0 - 3, X0 + 104.5, Y0 - 1)  # 4.5 × 2 m alineado con el eje
    r = _escena(road, [eje], ocultos=[auto])
    assert r["inferido_vehiculo"].area == pytest.approx(auto.area, rel=0.1)
    assert r["directo"].area + r["inferido_vehiculo"].area == pytest.approx(12 * L, rel=0.01)


def test_mancha_no_vehicular_no_se_infiere_como_vehiculo():
    eje, road = _recta()
    mancha = box(X0 + 100, Y0 - 1, X0 + 101, Y0 + 5)  # 1 × 6 m perpendicular al eje
    r = _escena(road, [eje], ocultos=[mancha])
    assert r["inferido_vehiculo"].is_empty


def test_curva_con_sombra():
    radio = 150.0
    arco = Point(X0, Y0 + radio).buffer(radio).exterior
    eje = LineString([arco.interpolate(radio * a) for a in np.linspace(0.0, 1.2, 80)])
    road = eje.buffer(6.0, cap_style="flat")
    sombra = Point(eje.interpolate(0.5, normalized=True)).buffer(10.0)
    r = _escena(road, [eje], ocultos=[sombra], sombra=sombra)
    assert r["directo"].area + r["inferido_sombra"].area == pytest.approx(road.area, rel=0.04)
    assert r["inferido_sombra"].area > 0.8 * sombra.intersection(road).area


def test_interseccion_en_cruz_no_cuenta_la_calle_transversal():
    eje, road = _recta()
    cruz = box(X0 + 200, Y0 - 100, X0 + 212, Y0 + 100)  # calle transversal de 12 m
    r = _escena(road.union(cruz), [eje])
    assert r["directo"].area == pytest.approx(12 * L, rel=0.02)
    assert r["excluido"].area > 1500  # brazos de la calle transversal


def test_camellon_vegetado_no_se_infiere():
    ejes = [LineString([(X0, Y0 + 10), (X0 + L, Y0 + 10)]), LineString([(X0, Y0 - 10), (X0 + L, Y0 - 10)])]
    road = box(X0, Y0 + 6.5, X0 + L, Y0 + 13.5).union(box(X0, Y0 - 13.5, X0 + L, Y0 - 6.5))
    camellon = box(X0, Y0 - 6.5, X0 + L, Y0 + 6.5)
    r = _escena(road, ejes, follaje=camellon)
    assert r["inferido_follaje"].area < 0.01 * camellon.area
    assert r["directo"].area == pytest.approx(road.area, rel=0.01)


@pytest.mark.parametrize("intensidad", [0.3, 0.6, 0.8])
def test_detector_sombra_por_intensidad(intensidad):
    h, w = 60, 120
    rgb = np.empty((3, h, w), np.float32)
    rgb[:] = np.array([0.42, 0.42, 0.44], np.float32)[:, None, None]
    rgb[:, :, 40:80] *= 1.0 - intensidad  # misma cromaticidad, menor luminancia
    clases = np.full((h, w), ASFALTO, np.uint8)
    clases[:, 40:80] = OTRO  # el segmentador no la reconoce como asfalto
    mask = contexto.detectar_sombra(rgb, clases, clases == ASFALTO)
    assert mask[:, 40:80].mean() > 0.85  # el borde abrupto (textura) pierde ~2 px por lado
    assert mask[:, :40].sum() == 0


def test_detector_sombra_no_marca_pintura_ni_color():
    h, w = 60, 120
    rgb = np.empty((3, h, w), np.float32)
    rgb[:] = np.array([0.42, 0.42, 0.44], np.float32)[:, None, None]
    rgb[:, :, 40:80] = np.array([0.15, 0.30, 0.10], np.float32)[:, None, None]  # oscuro pero verde
    clases = np.full((h, w), ASFALTO, np.uint8)
    clases[:, 40:80] = OTRO
    assert not contexto.detectar_sombra(rgb, clases, clases == ASFALTO).any()
