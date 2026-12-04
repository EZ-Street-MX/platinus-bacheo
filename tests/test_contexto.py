"""Reconstrucción contextual (contexto.reconstruir / detectar_sombra) con escenas sintéticas mínimas."""

import numpy as np
import pytest
from shapely.geometry import LineString, Point, box

from platinus import contexto
from platinus.segmentacion import ASFALTO, OTRO

from .sintetico import X0, Y0

L = 400.0
GSD = 0.1


def _escena(
    road, ejes, *, ocultos=(), sombra=None, follaje=None, nopav=None, topologia=None, gsd=GSD, otras_vias=None
):
    """road: calzada real; ocultos: partes no visibles; el fondo 'otro' rodea la calzada."""
    visible = road
    for o in ocultos:
        visible = visible.difference(o)
    fondo = box(X0 - 50, Y0 - 150, X0 + L + 50, Y0 + 150).difference(road)
    otro = fondo.difference(follaje or Point())
    ev = {"sombra": sombra, "follaje": follaje, "nopavimento": nopav, "otro": otro, "topologia": topologia,
          "otras_vias": otras_vias}  # fmt: skip
    vias = [(i + 1, e, 20.0) for i, e in enumerate(ejes)]
    return contexto.reconstruir(visible, vias, gsd, ev)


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
    r = _escena(road.union(cruz), [eje], topologia=[Point(X0 + 206, Y0)])  # nodo de cruce OSM
    assert r["directo"].area == pytest.approx(12 * L, rel=0.02)
    assert r["excluido"].area > 1500  # brazos de la calle transversal


def test_cruce_sin_nodo_osm_es_incierto_no_medido():
    """Asfalto que sigue más allá de la cota sin nodo que lo explique: borde desconocido -> incierto."""
    eje, road = _recta()
    cruz = box(X0 + 200, Y0 - 100, X0 + 212, Y0 + 100)
    r = _escena(road.union(cruz), [eje])
    assert r["directo"].area + r["incierto"].area == pytest.approx(12 * L, rel=0.02)
    assert 0 < r["incierto"].area <= 12 * 12 + 2 * 12 * 5  # solo las estaciones del cruce


def test_calzada_mas_ancha_que_la_cota_con_borde_claro_es_medida():
    eje = LineString([(X0, Y0), (X0 + L, Y0)])
    road = box(X0, Y0 - 30, X0 + L, Y0 + 30)  # 60 m reales, cota 20 m por lado, borde a 30 m < CTX_COTA_MAX_M
    r = _escena(road, [eje])
    assert r["directo"].area == pytest.approx(60 * L, rel=0.05)
    assert r["incierto"].area < 0.05 * 60 * L


def test_calzada_mas_ancha_que_la_cota_extendida_va_a_incierto():
    eje = LineString([(X0, Y0), (X0 + L, Y0)])
    road = box(X0, Y0 - 45, X0 + L, Y0 + 45)  # sin terminador antes de 35 m
    r = _escena(road, [eje])
    assert r["directo"].area < 0.05 * 90 * L
    assert r["incierto"].area > 0.5 * 40 * L


def test_saturacion_se_detecta_con_gsd_grueso():
    # con GSD 1 m la sonda de borde queda a cota + 1.5 m: `local` no debe truncarse a cota + 1 m
    eje = LineString([(X0, Y0), (X0 + L, Y0)])
    road = box(X0, Y0 - 45, X0 + L, Y0 + 45)  # sin terminador: borde real desconocido
    r = _escena(road, [eje], gsd=1.0)
    assert r["incierto"].area > 0.5 * 50 * L
    assert r["directo"].area < 0.5 * 90 * L


def test_estacionamiento_contiguo_no_entra_como_medido():
    eje = LineString([(X0, Y0), (X0 + L, Y0)])
    # calzada 12 m y lote contiguo de 22 m en un tramo (satura la cota de 20 m)
    road = box(X0, Y0 - 6, X0 + L, Y0 + 6)
    lote = box(X0 + 100, Y0 + 6, X0 + 300, Y0 + 28)
    r = _escena(road.union(lote), [eje])
    assert r["directo"].intersection(lote).area < 0.1 * lote.area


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


def _con_sombra(topologia=None, nopav=None, x0=150.0, largo=20.0, ejes_extra=()):
    eje, road = _recta()
    sombra = box(X0 + x0, Y0 - 9, X0 + x0 + largo, Y0 + 9)
    ev_nopav = nopav
    visible = road.difference(sombra)
    fondo = box(X0 - 50, Y0 - 150, X0 + L + 50, Y0 + 150).difference(road)
    ev = {"sombra": sombra, "otro": fondo, "nopavimento": ev_nopav, "topologia": topologia}
    return contexto.reconstruir(visible, [(1, eje, 20.0), *ejes_extra], GSD, ev), sombra


def test_nodo_de_interseccion_en_el_hueco_corta_la_interpolacion():
    r, _ = _con_sombra(topologia=[Point(X0 + 160, Y0)])
    assert r["inferido_sombra"].area == 0
    assert r["incierto"].area > 0.8 * 20 * 12


def test_nodo_de_interseccion_lejos_del_hueco_no_corta():
    r, _ = _con_sombra(topologia=[Point(X0 + 50, Y0)])
    assert r["inferido_sombra"].area == pytest.approx(20 * 12, rel=0.1)


def test_isla_visible_dentro_del_hueco_corta_la_interpolacion():
    isla = box(X0 + 165, Y0 - 1.5, X0 + 185, Y0 + 1.5)  # asoma fuera de la sombra (150-170)
    r, sombra = _con_sombra(nopav=isla)
    assert r["inferido_sombra"].area == 0
    assert r["inferido_sombra"].intersection(isla).area == 0


def test_hueco_con_asfalto_de_un_solo_lado_es_incierto():
    r, _ = _con_sombra(x0=L - 20.0, largo=20.0)  # la sombra llega al final del eje
    assert r["inferido_sombra"].area == 0
    assert r["incierto"].area > 0


def test_salto_de_ancho_entre_entrada_y_salida_no_se_interpola():
    eje, _ = _recta()
    road = box(X0, Y0 - 6, X0 + 160, Y0 + 6).union(box(X0 + 160, Y0 - 6, X0 + L, Y0 + 12))
    sombra = box(X0 + 140, Y0 - 9, X0 + 170, Y0 + 14)
    fondo = box(X0 - 50, Y0 - 150, X0 + L + 50, Y0 + 150).difference(road)
    r = contexto.reconstruir(
        road.difference(sombra), [(1, eje, 20.0)], GSD, {"sombra": sombra, "otro": fondo}
    )
    assert r["inferido_sombra"].area == 0


def test_calzadas_paralelas_solapadas_no_infieren_en_el_solape():
    e1 = LineString([(X0, Y0 - 3), (X0 + L, Y0 - 3)])
    e2 = LineString([(X0, Y0 + 3), (X0 + L, Y0 + 3)])
    road = box(X0, Y0 - 9, X0 + L, Y0 + 9)
    sombra = box(X0 + 150, Y0 - 12, X0 + 170, Y0 + 12)
    fondo = box(X0 - 50, Y0 - 150, X0 + L + 50, Y0 + 150).difference(road)
    r = contexto.reconstruir(
        road.difference(sombra), [(1, e1, 20.0), (2, e2, 20.0)], GSD, {"sombra": sombra, "otro": fondo}
    )
    assert r["inferido_sombra"].area + r["incierto"].area > 0
    solape = r["zonas_via"][1].intersection(r["zonas_via"][2])
    assert r["inferido_sombra"].intersection(solape).area < 1.0


def test_interseccion_robusta_tolera_geometria_invalida():
    from shapely.geometry import Polygon as P

    from platinus import contexto

    lazo = P([(0, 0), (10, 10), (10, 0), (0, 10)])  # autointersección: GEOS falla sin make_valid
    r = contexto._interseccion_robusta(lazo, P([(0, 0), (10, 0), (10, 10), (0, 10)]))
    assert abs(r.area - 50.0) < 1e-6


def test_asfalto_saturado_sobre_otra_via_osm_se_excluye_no_se_mide():
    eje = LineString([(X0, Y0), (X0 + L, Y0)])
    road = box(X0, Y0 - 45, X0 + L, Y0 + 45)  # sin terminador: satura
    transv = LineString([(X0 + 200, Y0 - 60), (X0 + 200, Y0 + 60)])
    base = _escena(road, [eje], gsd=1.0)
    r = _escena(road, [eje], gsd=1.0, otras_vias=[(transv, 8.0)])
    assert r["excluido"].area > base["excluido"].area + 400  # franja transversal fuera de la cota propia
    assert r["incierto"].area < base["incierto"].area - 400
    assert r["directo"].area == pytest.approx(base["directo"].area, rel=1e-6)  # nada se promueve a medido
    assert r["excluido"].difference(base["excluido"]).difference(transv.buffer(8.5)).area < 1.0
