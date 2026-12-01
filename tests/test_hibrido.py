"""Estrategia híbrida: puntos de control, interpolación sobre eje curvo, polígonos sin doble conteo."""

import math

import numpy as np
import pytest
from shapely.geometry import box

from platinus import corridor, hibrido, pipeline
from platinus.hibrido import PuntoControl

from . import sintetico as syn
from .sintetico import X0, Y0


def _data(*ways):
    return {"osm3s": {"timestamp_osm_base": "2026-01-01T00:00:00Z"}, "elements": list(ways)}


def _corr(nombre, *ways):
    data = _data(*ways)
    return corridor.identificar(nombre, fetch=lambda _q: data), data


def _recta(nombre="Calle Recta", largo=400.0, **tags):
    xy = [(X0 + i * 10.0, Y0) for i in range(int(largo / 10) + 1)]
    return syn.way_geom(
        1, list(range(1, len(xy) + 1)), xy, highway="tertiary", name=nombre, surface="asphalt", **tags
    )


def _pt(corr, cal, s, izq, der, fuente="campo", **kw):
    return PuntoControl(corr.nombre_osm, cal, s, izq, der, fuente, "2026-12-01", "test", **kw)


def test_geojson_ida_y_vuelta():
    p = PuntoControl(
        "Calle X", "AB1", 12.345, 3.2, 3.5, "kml", "2026-12-01", "ana", False, "campo", -110.9, 29.1
    )
    q = PuntoControl.desde_geojson(p.a_geojson())
    assert (q.vialidad, q.calzada_id, q.fuente, q.autor, q.motivo) == (
        "Calle X",
        "AB1",
        "kml",
        "ana",
        "campo",
    )
    assert (q.s_m, q.ancho_izq_m, q.ancho_der_m, q.lon, q.lat) == pytest.approx(
        (12.345, 3.2, 3.5, -110.9, 29.1), abs=0.01
    )
    assert p.a_geojson()["geometry"]["type"] == "Point"
    with pytest.raises(ValueError):
        PuntoControl("x", "AB1", 0, 3, 3, "google", "", "")


def test_trapecio_exacto_entre_dos_puntos():
    corr, _ = _corr("Calle Recta", _recta())
    cid = hibrido.construir_calzadas(corr)[0].id
    pts = [_pt(corr, cid, 100, 3, 3), _pt(corr, cid, 300, 5, 5)]
    modelo = hibrido.modelo_bordes(corr, pts)
    r = hibrido.poligonos(modelo)
    esperado = 100 * 6 + (6 + 10) / 2 * 200 + 100 * 10  # constante / trapecio / constante
    assert r["superficie"].asfalto.area == pytest.approx(esperado, rel=1e-6)
    cat = {k: g.area for k, g in r["por_categoria"].items()}
    assert cat["medido"] == pytest.approx(1600, rel=1e-6)  # entre los dos puntos (200 m < HIB_INTERP_MAX_M)
    assert cat["inferido"] == pytest.approx(1600, rel=1e-6)  # 100 m a cada lado: constante


def test_asimetria_izq_der_y_prioridad_de_fuente():
    corr, _ = _corr("Calle Recta", _recta())
    cid = hibrido.construir_calzadas(corr)[0].id
    pts = [_pt(corr, cid, 200, 2, 6, "lanes"), _pt(corr, cid, 200.2, 3, 4, "campo")]
    modelo = hibrido.modelo_bordes(corr, pts)
    assert [p.fuente for p in modelo.usados] == ["campo"]
    r = hibrido.poligonos(modelo)
    minx, miny, maxx, maxy = r["superficie"].asfalto.bounds
    assert (maxy - Y0, Y0 - miny) == pytest.approx((3, 4), abs=1e-6)  # izq = +y al ir de oeste a este


def test_distancia_grande_deja_estimado_la_mitad_central():
    corr, _ = _corr("Calle Larga", _recta("Calle Larga", 1000.0))
    cid = hibrido.construir_calzadas(corr)[0].id
    pts = [_pt(corr, cid, 0, 3, 3), _pt(corr, cid, 1000, 3, 3)]
    r = hibrido.poligonos(hibrido.modelo_bordes(corr, pts))
    cat = {k: g.area for k, g in r["por_categoria"].items()}
    assert cat["medido"] == pytest.approx(500 * 6, rel=1e-6)
    assert cat["estimado"] == pytest.approx(500 * 6, rel=1e-6)


def test_curva_con_dos_puntos_igual_a_la_integral_analitica():
    radio, n = 300.0, 400
    ang = np.linspace(0, math.pi / 2, n + 1)
    xy = [(X0 + radio * math.sin(a), Y0 + radio * (1 - math.cos(a))) for a in ang]
    way = syn.way_geom(
        1, list(range(1, n + 2)), xy, highway="primary", name="Avenida Curva", surface="asphalt"
    )
    corr, _ = _corr("Avenida Curva", way)
    cal = hibrido.construir_calzadas(corr)[0]
    largo = cal.longitud_m
    s1, s2 = 50.0, largo - 50.0
    pts = [_pt(corr, cal.id, s1, 4, 4), _pt(corr, cal.id, s2, 6, 6)]
    r = hibrido.poligonos(hibrido.modelo_bordes(corr, pts))
    # borde simétrico sobre eje curvo: Jacobiano 1-κn se cancela, área = ∫(L+R) ds
    esperado = 8 * s1 + (8 + 12) / 2 * (s2 - s1) + 12 * (largo - s2)
    assert r["superficie"].asfalto.area == pytest.approx(esperado, rel=0.005)


def test_dual_carriageway_no_cuenta_camellon_y_sin_puntos_igual_estimado():
    corr = corridor.identificar("Bulevar Prueba", fetch=syn.fetch_falso)
    assert {c.sentido for c in hibrido.construir_calzadas(corr)} == {corridor.SENT_AB, corridor.SENT_BA}
    modelo = hibrido.modelo_bordes(corr, [])
    r = hibrido.poligonos(modelo)
    sup = r["superficie"]
    assert sup.bruto.area == pytest.approx(2 * 7 * 1000, rel=0.005)
    assert not sup.bruto.intersects(box(X0 + 50, Y0 - 5, X0 + 950, Y0 + 5))  # camellón (13 m) fuera
    est = pipeline.analyze(["Bulevar Prueba"], consultar_exclusiones=False, fetch=syn.fetch_falso)[
        "vialidades"
    ][0]
    assert sup.asfalto.area == pytest.approx(est["neta_asfalto_m2"], rel=0.005)
    assert sup.no_confirmado.area == pytest.approx(est["no_confirmado_m2"], rel=0.005)


def test_sin_puntos_con_lanes_igual_al_modo_estimado():
    w1 = syn.way_geom(
        1,
        [1, 2, 3],
        [(X0, Y0), (X0 + 300, Y0), (X0 + 600, Y0 + 20)],
        highway="primary",
        name="Avenida Lanes",
        surface="asphalt",
        lanes="2",
    )
    w2 = syn.way_geom(
        2,
        [3, 4],
        [(X0 + 600, Y0 + 20), (X0 + 1000, Y0 + 20)],
        highway="primary",
        name="Avenida Lanes",
        surface="asphalt",
        lanes="3",
    )
    data = _data(w1, w2)
    r = hibrido.medir_hibrido("Avenida Lanes", fetch=lambda _q: data)
    est = pipeline.analyze(["Avenida Lanes"], consultar_exclusiones=False, fetch=lambda _q: data)[
        "vialidades"
    ][0]
    v = r["vialidades"][0]
    assert v["neta_asfalto_m2"] == pytest.approx(est["neta_asfalto_m2"], rel=0.005)
    assert r["modo"] == "hibrido"
    assert r["m2_por_categoria"]["estimado"] == pytest.approx(v["neta_asfalto_m2"], rel=1e-6)
    assert r["m2_por_categoria"]["medido"] == 0
    assert any("sin puntos de control" in a for a in v["advertencias"])
    assert r["bordes_calzada"]["features"]


def test_cruce_en_x_sin_doble_conteo():
    w = 8.0
    h = syn.way_geom(
        1,
        [1, 2, 3],
        [(X0, Y0), (X0 + 100, Y0), (X0 + 200, Y0)],
        highway="primary",
        name="Calle Equis",
        surface="asphalt",
        width=str(w),
    )
    v = syn.way_geom(
        2,
        [4, 2, 5],
        [(X0 + 100, Y0 - 100), (X0 + 100, Y0), (X0 + 100, Y0 + 100)],
        highway="primary",
        name="Calle Equis",
        surface="asphalt",
        width=str(w),
    )
    corr, _ = _corr("Calle Equis", h, v)
    modelo = hibrido.modelo_bordes(corr, [])
    r = hibrido.poligonos(modelo)
    assert r["superficie"].asfalto.area == pytest.approx(2 * w * 200 - w * w, rel=0.005)
    # dos vialidades distintas: lo ocupado por la primera no se cuenta en la segunda
    v2 = syn.way_geom(
        3,
        [6, 7],
        [(X0 + 100, Y0 - 100), (X0 + 100, Y0 + 100)],
        highway="primary",
        name="Calle Otra",
        surface="asphalt",
        width=str(w),
    )
    h2 = syn.way_geom(
        4,
        [8, 9],
        [(X0, Y0), (X0 + 200, Y0)],
        highway="primary",
        name="Calle Una",
        surface="asphalt",
        width=str(w),
    )
    c1, _ = _corr("Calle Una", h2)
    c2, _ = _corr("Calle Otra", v2)
    s1 = hibrido.poligonos(hibrido.modelo_bordes(c1, []))["superficie"]
    s2 = hibrido.poligonos(hibrido.modelo_bordes(c2, []), ocupado=s1.bruto)["superficie"]
    assert s1.asfalto.area + s2.asfalto.area == pytest.approx(2 * w * 200 - w * w, rel=0.005)
    assert s2.compartida.area == pytest.approx(w * w, rel=0.01)


def test_propuesta_incluye_lanes_y_cruces_y_no_excede_separacion():
    pts = [(X0 + 100 * i, Y0) for i in range(21)]
    w1 = syn.way_geom(1, list(range(1, 12)), pts[:11], highway="primary", name="Avenida Larga", lanes="2")
    w2 = syn.way_geom(2, list(range(11, 22)), pts[10:], highway="primary", name="Avenida Larga", lanes="3")
    cruce = syn.way_cruce(9, [5, 900], highway="secondary", name="Calle Transversal")
    corr, _ = _corr("Avenida Larga", w1, w2, cruce)
    props = hibrido.proponer_puntos(corr, max_sep_m=400)
    motivos = " | ".join(p.motivo for p in props)
    assert "cambio de carriles 2→3" in motivos and "Calle Transversal (antes)" in motivos
    assert "Calle Transversal (después)" in motivos
    assert all(p.propuesto and p.fuente == "lanes" and p.lon is not None for p in props)
    s = [p.s_m for p in props]
    assert s == sorted(s)
    assert max(b - a for a, b in zip(s, s[1:], strict=False)) <= 400 + 1e-6
    # recta sin eventos: solo extremos y relleno, sin exceder 1 punto cada max_sep_m
    corr2, _ = _corr("Calle Recta", _recta("Calle Recta", 2000.0))
    s2 = [p.s_m for p in hibrido.proponer_puntos(corr2, max_sep_m=400)]
    assert len(s2) <= 2000 / 400 + 2
    assert min(b - a for a, b in zip(s2, s2[1:], strict=False)) >= 0.9 * 400


def test_curvas_fuertes_generan_puntos():
    n = 100
    ang = np.linspace(0, math.pi / 2, n + 1)
    xy = [(X0 + 60 * math.sin(a) + 400, Y0 + 60 * (1 - math.cos(a))) for a in ang]
    recta1 = [(X0 + 400 - 400 + 50 * i, Y0) for i in range(8)]  # 0..350 m recto
    todo = recta1 + xy
    way = syn.way_geom(1, list(range(1, len(todo) + 1)), todo, highway="primary", name="Avenida Quiebre")
    corr, _ = _corr("Avenida Quiebre", way)
    assert any("curva" in p.motivo for p in hibrido.proponer_puntos(corr, max_sep_m=2000))


def test_puntos_no_validos_se_descartan_y_propuestos_no_se_usan():
    corr, _ = _corr("Calle Recta", _recta())
    cid = hibrido.construir_calzadas(corr)[0].id
    pts = [_pt(corr, "XX9", 10, 3, 3), _pt(corr, cid, 10, 3, 3, propuesto=True), _pt(corr, cid, 9999, 3, 3)]
    modelo = hibrido.modelo_bordes(corr, pts)
    assert modelo.usados == []
    assert len(modelo.descartados) == 2


def test_modo_unificado():
    with pytest.raises(ValueError):
        hibrido.medir("Calle Recta", "inexistente")
    with pytest.raises(ValueError):
        hibrido.medir("Calle Recta", "automatico")
    data = _data(_recta())
    r = hibrido.medir("Calle Recta", "estimado", consultar_exclusiones=False, fetch=lambda _q: data)
    assert r["modo"] == "estimado" and r["vialidades"][0]["encontrada"]
    r = hibrido.medir("Calle Recta", "hibrido", fetch=lambda _q: data)
    assert r["modo"] == "hibrido" and set(r["m2_por_categoria"]) == set(hibrido.CATEGORIAS)
