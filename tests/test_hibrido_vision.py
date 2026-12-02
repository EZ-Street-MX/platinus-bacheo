"""Motor híbrido de visión: tramos, votos y presupuesto con votantes simulados (sin pesos)."""

import numpy as np

from platinus import config
from platinus import hibrido_vision as hv
from platinus.segmentacion import ASFALTO, DESCONOCIDO, OTRO

H, W = 160, 480


def _escena(veg_desde=None):
    """Calzada oscura (filas 74-86) sobre fondo claro; vegetación opcional junto a la calzada."""
    rgb = np.full((H, W, 3), 180, np.uint8)
    rgb[74:86] = 70
    if veg_desde is not None:
        rgb[55:105, veg_desde:] = (60, 150, 50)
        rgb[74:86, veg_desde:] = 70  # la calzada sigue oscura; la vegetación está a los lados
    prior = np.zeros((H, W), bool)
    prior[76:84] = True
    return rgb, prior


def _clasico(rgb, prior, g):
    c = np.full(prior.shape, OTRO, np.uint8)
    c[73:87] = ASFALTO
    return c


def _voto(marca_filas):
    def f(rgb, prior, g):
        c = np.full(prior.shape, OTRO, np.uint8)
        c[marca_filas[0] : marca_filas[1]] = ASFALTO
        return c

    f.llamadas = 0
    return f


def test_apagado_por_defecto():
    assert config.HIBV_ACTIVO is False
    assert config.HIBV_VOTOS_MIN >= 2


def test_votos_un_solo_voto_nunca_es_asfalto():
    a = np.array([[1, 1, 0, 0]], bool)
    b = np.array([[1, 0, 1, 0]], bool)
    c = hv.votos_a_clases([a, b], [np.full(a.shape, OTRO, np.uint8)] * 2, voto_min=2)
    assert c.tolist() == [[ASFALTO, DESCONOCIDO, DESCONOCIDO, OTRO]]
    c3 = hv.votos_a_clases([a, b, a], [np.full(a.shape, OTRO, np.uint8)] * 3, voto_min=3)
    assert c3.tolist() == [[ASFALTO, DESCONOCIDO, DESCONOCIDO, OTRO]]


def test_dificultad_banderas_y_nan():
    ok = dict(contraste=40.0, sombra_frac=0.0, veg_frac=0.0, techos_frac=float("nan"), veg_eje_frac=0.0,
              acuerdo_eje=0.95, ancho_clasico_m=8.0, desfase_m=1.0)  # fmt: skip
    p, b = hv.dificultad(ok)
    assert p < 1 and not b
    p, b = hv.dificultad({**ok, "techos_frac": 0.5})
    assert p >= 1 and b == ["techos_frac"]
    p, b = hv.dificultad({**ok, "ancho_clasico_m": 30.0, "contraste": 3.0})
    assert set(b) == {"ancho_clasico_m", "contraste"}
    assert hv.dificultad({**ok, "contraste": float("nan")})[0] >= 1  # vía no corroborada


def test_tramos_cubren_el_corredor():
    _, prior = _escena()
    cid, _ = hv.asignar_tramos(prior, 1.0)
    assert (cid[prior] >= 0).all()
    assert len(np.unique(cid[prior])) >= int(np.ceil(W / config.HIBV_CELDA_M))
    assert cid[0, 0] == -1  # lejos del corredor


def test_facil_solo_clasico_sin_llamar_modelos():
    rgb, prior = _escena()
    llamadas = []
    vot = {"a": lambda *x: llamadas.append(1), "b": lambda *x: llamadas.append(1)}
    r = hv.analizar(rgb, prior, 1.0, votantes=vot, clasico=_clasico)
    assert not llamadas and not any(t["dificil"] for t in r["tramos"])
    assert (r["clases"][73:87] == ASFALTO).all()
    assert set(np.unique(r["estado"])) <= {hv.E_FUERA, hv.E_FACIL}


def test_dificil_dos_votos_medido_uno_incierto():
    rgb, prior = _escena(veg_desde=240)
    sam, dino = _voto((76, 84)), _voto((74, 80))  # sam estrecho; dino cubre solo la mitad superior
    r = hv.analizar(rgb, prior, 1.0, votantes={"sam2": sam, "dino": dino}, clasico=_clasico)
    dif = [t for t in r["tramos"] if t["dificil"]]
    assert dif and all(t["estado"] == "dificil_procesado" for t in dif)
    c = r["clases"]
    assert (c[73:87, :200] == ASFALTO).all()  # tramos fáciles intactos (clásico)
    zona = c[:, 300:420]
    assert (zona[76:80] == ASFALTO).all()  # clásico + sam + dino
    assert (zona[80:84] == ASFALTO).all()  # clásico + sam
    assert (zona[74:76] == ASFALTO).all()  # clásico + dino
    assert (zona[73:74] == DESCONOCIDO).all() and (zona[84:87] == DESCONOCIDO).all()  # 1 voto -> incierto
    assert (r["estado"][73:87, 300:420] == hv.E_PROCESADO).all()


def test_sin_presupuesto_o_sin_modelos_es_incierto_no_m2():
    rgb, prior = _escena(veg_desde=240)
    v = {"sam2": _voto((76, 84)), "dino": _voto((74, 80))}
    r = hv.analizar(rgb, prior, 1.0, votantes=v, clasico=_clasico, presupuesto_s_km2=0.0)
    assert (r["clases"][73:87, 300:420] == DESCONOCIDO).all()
    assert (r["clases"][73:87, :200] == ASFALTO).all()
    assert hv.NOMBRES_ESTADO[hv.E_SIN_PRESUPUESTO] in {t["estado"] for t in r["tramos"]}

    def roto(*a):
        raise FileNotFoundError("sin pesos")

    r = hv.analizar(rgb, prior, 1.0, votantes={"sam2": roto, "dino": roto}, clasico=_clasico)
    assert (r["clases"][73:87, 300:420] == DESCONOCIDO).all()  # el clásico solo no basta en tramos difíciles
    assert r["metodos"] == []


def test_enganche_alinear_se_aplica_primero():
    rgb, prior = _escena()
    vistos = []

    def alinear(p):
        vistos.append(p.sum())
        out = np.roll(p, 0, axis=0)
        return out

    hv.segmentar(rgb, prior, 1.0, alinear=alinear, clasico=_clasico, votantes={})
    assert vistos == [prior.sum()]
