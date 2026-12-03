import numpy as np
from shapely.geometry import LineString

from platinus import concreto


def _img(valor, juntas=False):
    a = np.full((200, 200, 3), valor, np.uint8)
    if juntas:
        a[:, ::5, :] = max(valor - 40, 0)
    return a


def test_juntas_periodicas_dan_mas_energia_que_liso():
    lin = LineString([(10, 100), (190, 100)])
    px, p = concreto.muestrear_banda(_img(150, True), (0.0, 200.0), 1.0, lin, 1.5)
    _, p2 = concreto.muestrear_banda(_img(150), (0.0, 200.0), 1.0, lin, 1.5)
    assert concreto.energia_juntas(p) > 0.3
    assert np.isnan(concreto.energia_juntas(p2))
    assert concreto.caracteristicas(px, p)["n_px"] > 30


def test_apagado_nunca_decide_concreto():
    c = {"v_med": 0.9, "s_med": 0.0, "rb_med": 0.0, "mad_v": 0.0, "junta": 0.9, "n_px": 100}
    m = {"mu": [0] * 5, "sd": [1] * 5, "w": [5] * 5, "b": 5.0}
    assert concreto.es_concreto(c, m) == (False, 0.0)
    assert concreto.es_concreto(None, m) == (False, 0.0)
