"""Continuidad (v10x2): calle de 200 m sobre y=0, medida en x 0-80 y 110-200, franja incierta al centro."""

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


def test_anchos_muy_distintos_no_rellena():
    res, vias = _caso(w_izq=4, w_der=4, w2_izq=9, w2_der=9)  # dif. 5 m > CONT_DIF_ANCHO_MAX_M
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


def test_lado_independiente_un_lado_cumple_y_el_otro_no():
    res, vias = _caso()
    res["directo"] = (
        box(0, 0, 80, 6).union(box(0, -4, 80, 0)).union(box(110, 0, 200, 6)).union(box(110, -10, 200, 0))
    )
    res, diag = _correr(res, vias)  # izq. 6/6 consistente; der. 4 vs 10 (dif. 6 m) no
    inf = res["inferido_continuidad"]
    assert abs(inf.area - 30 * 6) < 3.0 and inf.bounds[1] >= -0.1 and diag["ancho_distinto"] > 0


def test_ancho_distinto_moderado_usa_el_semiancho_menor():
    res, vias = _caso(w_izq=4, w_der=4, w2_izq=7, w2_der=7)  # dif. 3 m: entre 1.5 y 4
    res, diag = _correr(res, vias)
    inf = res["inferido_continuidad"]
    assert abs(inf.area - 30 * 8) < 3.0  # 4 m por lado (el menor), nunca 7
    assert inf.bounds[3] <= 4.1 and inf.bounds[1] >= -4.1 and diag["ok_ancho_menor"] > 0
    assert res["incierto"].area > 30 * 18 - 30 * 8 - 3  # el sobrante sigue incierto


def _cadena(sat_izq, sat_der):
    """Vecinos saturados (asfalto medido hasta la cota 12 m) pegados a la franja de 20 m (x 80-100)."""
    res, vias = _caso(g0=80, g1=100)
    r = 12.0
    res["directo"] = (
        box(0, -6, 80 - sat_izq, 6).union(box(80 - sat_izq, -r, 80, r))
        .union(box(100, -r, 100 + sat_der, r)).union(box(100 + sat_der, -6, 200, 6))
    )  # fmt: skip
    return res, vias


def test_cadena_saturada_corta_se_rellena():
    res, vias = _cadena(10, 6)  # 10 + 20 + 6 = 36 m sin vecino medido (<= 40)
    res, diag = _correr(res, vias)
    assert abs(res["inferido_continuidad"].area - 20 * 12) < 3.0 and diag["ok_cadena_saturada"] > 0


def test_cadena_saturada_larga_no_se_rellena():
    res, vias = _cadena(25, 25)  # 70 m sin vecino medido
    res, diag = _correr(res, vias)
    assert res.get("inferido_continuidad") is None and diag["largo"] > 0


def test_via_corta_con_menos_estaciones_que_la_ventana():
    linea = LineString([(0, 0), (60, 0)])  # 30 estaciones < ventana de dilatación
    franja = box(24, -9, 36, 9)
    vacio = box(0, 0, 0, 0)
    res = {
        "directo": box(0, -6, 24, 6).union(box(36, -6, 60, 6)),
        "inferido_sombra": vacio, "inferido_vehiculo": vacio, "inferido_follaje": vacio, "excluido": vacio,
        "incierto": franja, "zonas_via": {"v": box(0, -12, 60, 12)},
        "incierto_causas": [("fallo_algoritmo", "cota_saturada:supera_techo_via", franja)],
    }  # fmt: skip
    res, _ = _correr(res, [("v", linea, 12.0)])
    assert res["inferido_continuidad"].area > 100


def test_tramo_largo_se_recorta_en_borde_de_imagen_fiable():
    res, vias = _caso(g0=60, g1=120)  # 60 m > 40
    borde = LineString([(x, 6.0) for x in range(84, 97, 2)])  # borde izq. fiable (estado 0) a 6 m, x 84-96
    res["bordes"] = [("v", "izq", 0, borde)]
    res, diag = _correr(res, vias)
    inf = res["inferido_continuidad"]
    assert (
        inf.bounds[1] >= -0.1 and 40 < inf.area < 50 * 6
    )  # solo el lado izq.; el der. (sin borde) sigue incierto
    assert diag["largo"] > 0  # el lado derecho no tiene borde: tramo largo, incierto


def test_puente_que_cruzaria_una_manzana_se_recorta():
    res, vias = _caso()  # vecinos de 6 m por lado
    manzana = box(-10, 4, 210, 40)  # manzana (ya contraída) al norte: derecho de vía hasta y = 4
    res, diag = _correr(res, vias, manzanas=manzana)
    inf = res["inferido_continuidad"]
    assert inf.bounds[3] <= 4.05 and diag["ok_sin_manzana"] == 0
    assert abs(inf.area - 30 * (4 + 6)) < 4.0  # lado norte recortado a 4 m, lado sur sin cambio


def test_semiancho_vecino_que_invade_manzana_usa_el_recortado():
    res, vias = _caso(w_izq=8, w_der=6, w2_izq=8, w2_der=6)  # el vecino norte (8 m) ya invade la manzana
    manzana = box(-10, 5, 210, 40)
    res, _ = _correr(res, vias, manzanas=manzana)
    inf = res["inferido_continuidad"]
    assert inf.bounds[3] <= 5.05  # base = 5 m (recortada), no 8 m
    assert inf.bounds[1] >= -6.05


def test_vecinos_anchos_atipicos_puente_limitado_por_la_mediana():
    linea = LineString([(0, 0), (400, 0)])
    vacio = box(0, 0, 0, 0)
    franja = box(180, -11, 210, 11)
    # tramo medido típico de 5 m por lado; solo los 12 m junto a la franja son atípicos (9 m)
    directo = (
        box(0, -5, 168, 5).union(box(168, -9, 180, 9)).union(box(210, -9, 222, 9)).union(box(222, -5, 400, 5))
    )
    res = {
        "directo": directo, "inferido_sombra": vacio, "inferido_vehiculo": vacio, "inferido_follaje": vacio,
        "excluido": vacio, "incierto": franja, "zonas_via": {"v": box(0, -14, 400, 14)},
        "incierto_causas": [("fallo_algoritmo", "cota_saturada:supera_techo_via", franja)],
    }  # fmt: skip
    res, diag = _correr(res, [("v", linea, 14.0)])
    inf = res["inferido_continuidad"]
    assert inf.bounds[3] <= 5.1 and inf.bounds[1] >= -5.1  # mediana 5 m, no los 9 m de los vecinos
    assert diag["ok_limitado_mediana"] > 0


def test_ventana_con_poco_medido_no_rellena():
    res, vias = _caso(g0=8, g1=42)  # solo 8 + 8 = 16 m medidos en la ventana (< 20 m)
    res["directo"] = box(0, -6, 8, 6).union(box(42, -6, 50, 6))
    res["zonas_via"] = {"v": box(0, -12, 50, 12)}
    res, diag = _correr(res, [("v", LineString([(0, 0), (50, 0)]), 12.0)])
    assert res.get("inferido_continuidad") is None and diag["sin_medido_ventana"] > 0


def test_sin_manzana_mgn_mantiene_la_regla_y_se_cuenta_aparte():
    res, vias = _caso()
    res, diag = _correr(res, vias, manzanas=None)
    assert abs(res["inferido_continuidad"].area - 30 * 12) < 3.0
    assert diag["ok_sin_manzana"] > 300
