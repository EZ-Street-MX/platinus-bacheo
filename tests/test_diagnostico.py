import numpy as np
from shapely.geometry import box

from platinus import diagnostico as d


def _leer(color):
    def f(ruta, tr, nx, ny):
        rgb = np.zeros((3, ny, nx), np.float32)
        rgb[:] = np.array(color, np.float32)[:, None, None]
        return rgb, np.ones((ny, nx), bool)

    return f


def test_particion_disjunta_suma_incierto():
    inc = box(0, 0, 20, 10)
    piezas = [("fallo_algoritmo", "cota_saturada", box(0, 0, 5, 10)),
              ("error_geometrico", "calzadas_solapadas", box(4, 0, 8, 10))]  # fmt: skip
    t = d.particionar(piezas, inc)
    assert abs(sum(x["area_m2"] for x in t) - 200) < 0.1
    m = d.m2_por_causa(t)
    assert m["fallo_algoritmo"] == 50 and m["error_geometrico"] == 30 and m["sin_informacion"] == 120


def test_piezas_fuera_del_incierto_no_suman():
    t = d.particionar([("cambio_historico", "x", box(0, 0, 100, 100))], box(0, 0, 4, 4))
    assert sum(x["area_m2"] for x in t) == 16


def test_senal_raster_sombra_vegetacion_material():
    ind = [("indeterminada", "residual_sin_explicar", box(0, 0, 10, 10))]
    casos = [((5, 5, 5), "sombra"), ((40, 160, 40), "vegetacion"),
             ((220, 220, 215), "confusion_material"), ((110, 110, 108), "falta_contraste")]  # fmt: skip
    for color, esperado in casos:
        t = d.particionar(ind, box(0, 0, 10, 10), ruta="x", gsd_m=0.5, leer=_leer(color))
        assert t[0]["causa"] == esperado, (color, t[0])


def test_baja_resolucion_y_vehiculo():
    assert (
        d.causa_por_senal({"v": 0.4, "sombra": 0, "veg": 0, "pav": 0.9}, 5, 0.8, 1.0)[0] == "baja_resolucion"
    )
    e = {"v": 0.4, "sombra": 0, "veg": 0, "pav": 0.1}
    assert d.causa_por_senal(e, 10, 3, 0.3)[0] == "vehiculo"


def test_causa_base_no_se_reasigna():
    t = d.particionar([("fallo_algoritmo", "cota_saturada", box(0, 0, 10, 10))], box(0, 0, 10, 10),
                      ruta="x", gsd_m=0.5, leer=_leer((5, 5, 5)))  # fmt: skip
    assert t[0]["causa"] == "fallo_algoritmo" and t[0]["senal"].startswith("sombra")


def test_csv(tmp_path):
    d.escribir_csv(tmp_path / "a.csv", {"v": {"sombra": 2.0, "fallo_algoritmo": 3.0}})
    assert "v,2.0" in (tmp_path / "a.csv").read_text() and "5.0" in (tmp_path / "a.csv").read_text()


def test_geometria_plana_acepta_featurecollection():
    from platinus import geo

    fc = d.a_featurecollection(
        d.particionar([("fallo_algoritmo", "x", box(0, 0, 2, 2))], box(0, 0, 2, 2)),
        lambda g: __import__("shapely").geometry.mapping(g),
    )
    assert geo.geometria_plana(fc)["type"] in ("Polygon", "MultiPolygon")
    assert geo.geometria_plana({"type": "Polygon", "coordinates": []})["type"] == "Polygon"
    assert fc["features"][0]["properties"]["causa"] == "fallo_algoritmo"
    assert set(fc["features"][0]["properties"]) >= {"causa", "metodos", "acuerdo", "confianza"}


VERDE = (60, 110, 50)  # exg alto, no pavimento


def test_terreno_verde_sin_calzada_se_rechaza():
    g = box(0, 0, 10, 10)
    for det, causa in (("cota_saturada:asfalto_mas_alla_de_ext", "sin_calzada_visible"),
                       ("interrupcion_artificial:tramo_largo", "sin_calzada_visible"),
                       ("via_no_visible_en_imagen", "cambio_historico")):  # fmt: skip
        t = d.particionar([("fallo_algoritmo", det, g)], g, ruta="x", gsd_m=0.5, leer=_leer(VERDE))
        assert t[0]["destino"] == "rechazado" and t[0]["causa"] == causa, (det, t[0])
        assert abs(sum(x["area_m2"] for x in t) - 100) < 1e-6  # la partición sigue sumando el incierto


def test_firma_terreno_exige_mas_verde_que_el_asfalto_medido():
    e = {"v": 0.4, "sombra": 0.0, "veg": 0.92, "pav": 0.05}
    assert d.firma_terreno(e, None)
    assert not d.firma_terreno(
        e, {"v": 0.4, "sombra": 0.0, "veg": 0.90, "pav": 0.1}
    )  # asfalto igual de verde
    assert d.firma_terreno(e, {"v": 0.4, "sombra": 0.0, "veg": 0.60, "pav": 0.3})
    assert not d.firma_terreno({**e, "pav": 0.3}, None)


def test_pavimento_no_se_rechaza_y_tramo_largo_deja_de_ser_fallo():
    g = box(0, 0, 10, 10)
    t = d.particionar([("fallo_algoritmo", "interrupcion_artificial:tramo_largo", g)], g, ruta="x", gsd_m=0.5,
                      leer=_leer((100, 100, 100)))  # fmt: skip
    assert t[0]["destino"] == "incierto" and t[0]["causa"] == "falta_contraste"
    det = "cota_saturada:asfalto_mas_alla_de_ext"
    t = d.particionar([("fallo_algoritmo", det, g)], g, ruta="x", gsd_m=0.5,
                      leer=_leer((100, 100, 100)))  # fmt: skip
    assert t[0]["destino"] == "incierto" and t[0]["causa"] == "fallo_algoritmo"
