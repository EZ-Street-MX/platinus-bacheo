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
    assert abs(cy - 100.0) <= 1.0  # resolución del perfil: 1 m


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


def test_recupera_eje_desplazado_12m_dentro_de_busqueda_15m():
    (nuevo, info), prior = _alinear(88.0)  # 12 m: fuera de los 8 m de la versión anterior
    assert any(i["movido"] for i in info)
    assert abs(nuevo.intersection(prior.buffer(25)).centroid.y - 100.0) < 1.5


def test_calzada_mas_ancha_que_el_prior_no_se_mueve():
    # pavimento de 30 m con el eje dentro: la banda ya cae sobre pavimento, no hay que correrla
    (nuevo, info), prior = _alinear(104.0, ancho=30.0)
    assert not any(i["movido"] for i in info) and nuevo.equals(prior)


def test_desfase_en_el_limite_de_busqueda_queda_sin_mover():
    (nuevo, info), prior = _alinear(80.0)  # 20 m > 15 m: el pico no es alcanzable
    assert not any(i["movido"] for i in info) and nuevo.equals(prior)


def test_atipico_se_anula_por_continuidad():
    fila = [
        {"movido": True, "evidencia": True, "t_m": 2.0, "dx_m": 0, "dy_m": 2.0},
        {"movido": True, "evidencia": True, "t_m": 13.0, "dx_m": 0, "dy_m": 13.0},
        {"movido": True, "evidencia": True, "t_m": 3.0, "dx_m": 0, "dy_m": 3.0},
    ]
    ce._consistentes(fila)
    assert [i["movido"] for i in fila] == [True, False, True] and fila[1]["motivo"] == "atípico"


def test_dos_ejes_con_camellon_se_alinean_por_separado():
    # dos calzadas (y=100 y y=140) con ejes OSM desfasados en sentidos opuestos; cada una se corrige sola
    def leer(_r, tr, w, h):
        y = tr.f + tr.e * (np.arange(h) + 0.5)
        rgb = np.empty((3, h, w), np.float32)
        rgb[:] = np.array([175, 150, 115])[:, None, None]
        for yc in (100.0, 140.0):
            rgb[:, np.abs(y - yc) < 5, :] = np.array([70, 72, 75])[:, None, None]
        rgb += np.random.default_rng(0).normal(0, 1.5, rgb.shape)
        return np.clip(rgb, 1, 255), np.ones((h, w), bool)

    e1, e2 = LineString([(20, 95), (380, 95)]), LineString([(20, 145), (380, 145)])
    prior = e1.buffer(5.5, cap_style="flat").union(e2.buffer(5.5, cap_style="flat"))
    nuevo, info = ce.alinear_prior([e1, e2], prior, "x.tif", 1.0, leer=leer)
    for yc in (100.0, 140.0):
        franja = nuevo.intersection(
            LineString([(20, yc - 15), (380, yc - 15), (380, yc + 15), (20, yc + 15)]).convex_hull
        )
        assert abs(franja.centroid.y - yc) < 1.5


def test_desplazamiento_grande_aislado_no_se_acepta():
    solo = [{"movido": True, "evidencia": True, "t_m": 11.0, "dx_m": 0, "dy_m": 11.0}]
    ce._consistentes(solo)
    assert not solo[0]["movido"] and solo[0]["motivo"] == "sin respaldo"
    par = [{"movido": True, "evidencia": True, "t_m": t, "dx_m": 0, "dy_m": t} for t in (9.0, 10.0)]
    ce._consistentes(par)
    assert all(i["movido"] for i in par)


def test_poligonos_descarta_lineas_sueltas():
    from shapely.geometry import GeometryCollection, Point, box

    gc = GeometryCollection([box(0, 0, 1, 1), LineString([(2, 0), (3, 0)]), Point(5, 5)])
    assert ce._poligonos(gc).geom_type == "Polygon" and ce._poligonos(gc).area == 1.0
    assert ce._poligonos(GeometryCollection([LineString([(0, 0), (1, 0)])])).is_empty
