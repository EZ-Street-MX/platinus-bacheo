"""Continuidad (v10x): calle de 200 m sobre y=0, medida en x∈[0,80] y [110,200], franja incierta al centro."""

from collections import Counter

from shapely.geometry import LineString, Point, box

from platinus import continuidad


def _caso(g0=80, g1=110, w_izq=6, w_der=6, w2_izq=None, w2_der=None):
    w2_izq = w_izq if w2_izq is None else w2_izq
    w2_der = w_der if w2_der is None else w2_der
    linea = LineString([(0, 0), (200, 0)])
    directo = box(0, -w_der, g0, w_izq).union(box(g1, -w2_der, 200, w2_izq))
    franja = box(g0, -9, g1, 9)  # el incierto cubre más que el ancho vecino (asfalto saturado de lado a lado)
    res = {
        "directo": directo, "inferido_sombra": box(0, 0, 0, 0), "inferido_vehiculo": box(0, 0, 0, 0),
        "inferido_follaje": box(0, 0, 0, 0), "excluido": box(0, 0, 0, 0), "incierto": franja,
        "zonas_via": {"v": box(0, -12, 200, 12)},
        "incierto_causas": [("fallo_algoritmo", "cota_saturada:supera_techo_via", franja)],
    }  # fmt: skip
    return res, [("v", linea, 12.0)]


def _correr(res, vias, **kw):
    diag = Counter()
    continuidad.aplicar(res, vias, diag=diag, **kw)
    return res, diag


def test_franja_entre_tramos_iguales_se_rellena_sin_exceder_vecinos():
    res, vias = _caso()
    res, diag = _correr(res, vias)
    inf = res["inferido_continuidad"]
    assert abs(inf.area - 30 * 12) < 3.0  # puente = 30 m × 12 m (no los 18 m de la franja incierta)
    assert inf.bounds[1] >= -6.1 and inf.bounds[3] <= 6.1
    assert abs(res["incierto"].area - (30 * 18 - 30 * 12)) < 3.0  # el exceso sobre los vecinos sigue incierto
    assert diag["ok"] > 0


def test_interpola_linealmente_entre_anchos_distintos_consistentes():
    res, vias = _caso(w_izq=5, w_der=5, w2_izq=6, w2_der=6)
    res, _ = _correr(res, vias)
    inf = res["inferido_continuidad"]
    assert 30 * 10 < inf.area < 30 * 12  # media 5.5 por lado
    assert inf.bounds[3] <= 6.1


def test_anchos_inconsistentes_no_rellena():
    res, vias = _caso(w_izq=4, w_der=4, w2_izq=7, w2_der=7)
    res, diag = _correr(res, vias)
    assert res.get("inferido_continuidad") is None and diag["ancho_distinto"] > 0


def test_franja_larga_no_rellena():
    res, vias = _caso(g0=60, g1=120)
    res, diag = _correr(res, vias)
    assert res.get("inferido_continuidad") is None and diag["largo"] > 0


def test_cruce_en_la_franja_no_rellena():
    res, vias = _caso()
    res, diag = _correr(res, vias, topologia=[Point(95, 0)])
    assert res.get("inferido_continuidad") is None and diag["cruce"] > 0


def test_otra_via_osm_no_rellena():
    res, vias = _caso()
    transversal = LineString([(95, -30), (95, 30)])
    res, diag = _correr(res, vias, otras_vias=[(transversal, 8.0)])
    assert res.get("inferido_continuidad") is None and diag["otra_via"] > 0


def test_mancha_compacta_no_bloquea_y_se_descuenta():
    res, vias = _caso()
    mancha = box(93, 1, 96, 3)  # 3 × 2 m (sombra/vehículo/árbol)
    res, _ = _correr(res, vias, nopav=mancha)
    inf = res["inferido_continuidad"]
    assert abs(inf.area - (30 * 12 - 6)) < 3.0 and not inf.intersects(mancha.buffer(-0.01))


def test_camellon_longitudinal_bloquea():
    res, vias = _caso()
    camellon = box(40, -1, 160, 1)  # 120 × 2 m paralelo al eje
    res, diag = _correr(res, vias, nopav=camellon)
    assert res.get("inferido_continuidad") is None and diag["camellon"] > 0


def test_concreto_compacto_grande_bloquea():
    res, vias = _caso()
    res, diag = _correr(res, vias, nopav=box(90, -4, 100, 4))  # 80 m², no alargado
    assert res.get("inferido_continuidad") is None and diag["concreto"] > 0


def test_sin_vecino_medido_a_un_lado_no_rellena():
    res, vias = _caso()
    res["directo"] = box(0, -6, 80, 6)  # no hay tramo medido después de la franja
    res, diag = _correr(res, vias)
    assert res.get("inferido_continuidad") is None and diag["sin_vecino"] > 0


def test_solo_fallo_algoritmo_se_toca():
    res, vias = _caso()
    c = res["incierto_causas"][0]
    res["incierto_causas"] = [("error_geometrico", "cota_saturada:cruce_cercano", c[2])]
    res, _ = _correr(res, vias)
    assert res.get("inferido_continuidad") is None


def test_bandera_apagada_por_omision(monkeypatch):
    from platinus import config

    assert config.CONTINUIDAD_ACTIVA is False


def test_dos_franjas_separadas_por_tramo_medido_corto_se_unen():
    res, vias = _caso(g0=80, g1=90)
    f2 = box(92, -9, 105, 9)  # segunda franja a 2 m de la primera: sin un vecino medido de >= 4 m entre ambas
    res["directo"] = box(0, -6, 80, 6).union(box(90, -6, 92, 6)).union(box(105, -6, 200, 6))
    res["incierto"] = res["incierto"].union(f2)
    res["incierto_causas"].append(("fallo_algoritmo", "interrupcion_artificial:tramo_largo", f2))
    res, _ = _correr(res, vias)
    assert res["inferido_continuidad"].area > 0.9 * (10 * 12 + 13 * 12)
