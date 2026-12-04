from shapely.geometry import LineString, box

from platinus import validacion
from scripts import validar_prioritarias as vp


def test_anchos_locales_y_saltos():
    eje = LineString([(0, 0), (200, 0)])
    util = box(0, -5, 100, 5).union(box(100, -10, 200, 10))
    w = validacion.anchos_locales(eje, util, 15.0, 25.0)
    assert len(w) == 8
    assert round(w[0]) == 10 and round(w[-1]) == 20
    s = validacion.salto_ancho(w)
    assert s["razon_p90_p10"] == 2.0 and s["frac_sin_medicion"] == 0.0


def test_salto_pocos_datos():
    s = validacion.salto_ancho([0, 0, 5])
    assert s["razon_p90_p10"] is None and s["frac_sin_medicion"] == round(2 / 3, 4)


def test_coherencia_calzadas():
    assert validacion.coherencia_calzadas([(500, 10, 10)]) is None
    assert validacion.coherencia_calzadas([(500, 10, 10), (400, 10, 10)]) == 0.0
    assert validacion.coherencia_calzadas([(500, 10, 10), (400, 5, 10)]) == 0.5
    assert validacion.coherencia_calzadas([(500, 10, 10), (50, 5, 10)]) is None


def test_consistencia_hojas():
    reg = box(0, 0, 10, 10)
    r = validacion.consistencia_hojas(box(0, 0, 10, 5), box(0, 0, 10, 10), reg)
    assert r["dif_pct"] == 100.0 and r["iou"] == 0.5


def _base(**kw):
    d = {"medido_m2": 900, "inferido_m2": 50, "total_clasificado_m2": 1000, "frac_incierta": 0.05,
         "m2_por_m": 12, "m2m_esperado_min": 10, "m2m_esperado_max": 14}
    return {**d, **kw}


def test_clasificar():
    assert validacion.clasificar_via(_base())[0] == "confiable"
    assert validacion.clasificar_via({"error": "x"})[0] == "insuficiente"
    assert validacion.clasificar_via(_base(medido_m2=100, inferido_m2=0))[0] == "insuficiente"
    c, m = validacion.clasificar_via(_base(m2_por_m=40, sin_evidencia_2010=True, razon_p90_p10=5))
    assert c == "revisar" and len(m) == 3


def test_csv(tmp_path):
    ruta = tmp_path / "x.csv"
    vp.escribir_csv([{"vialidad": "A", "clase": "revisar", "extra": 1}], ruta)
    assert ruta.read_text(encoding="utf-8").splitlines()[1].startswith("A,revisar")
