import pytest
from fastapi.testclient import TestClient
from shapely.geometry import box

from platinus import api, correcciones, geo


def pol(x1, x2, y=3200000):
    return geo.a_geojson(box(x1, y, x2, y + 10))


def punto(x, y=3200005):
    return {"type": "Point", "coordinates": geo.punto_a_wgs84(x, y)}


def vial(nombre, x):
    return {
        "nombre_consultado": nombre,
        "geometrias_clases": {"asfalto": pol(x, x + 10)},
        "inicio": punto(x),
        "fin": punto(x + 10),
        "asfalto_m2": 100,
        "concreto_m2": 0,
    }


def test_agregar_recortar_y_deduplicar():
    inicial = {"tipo": "medicion_imagen", "vialidades": [vial("A", 500000), vial("B", 500010)]}
    operaciones = [
        {"vialidad": "A", "tipo": "agregar", "clase": "asfalto", "geometria": pol(500008, 500015)},
        {"vialidad": "A", "tipo": "eliminar", "geometria": pol(500000, 500003)},
    ]
    a, b = correcciones.aplicar(inicial, operaciones)["vialidades"]
    assert a["asfalto_m2"] == pytest.approx(120, abs=2)
    assert b["asfalto_m2"] == pytest.approx(50, abs=2)
    assert a["correccion_superficie"]["delta_pct"] == pytest.approx(20, abs=2)
    assert inicial["vialidades"][0]["asfalto_m2"] == 100


def test_extremo_perpendicular():
    inicial = {"tipo": "medicion_imagen", "vialidades": [vial("A", 500000)]}
    op = {"vialidad": "A", "tipo": "limite", "extremo": "fin", "geometria": punto(500006)}
    v = correcciones.aplicar(inicial, [op])["vialidades"][0]
    assert v["asfalto_m2"] == pytest.approx(60, abs=2)
    assert v["fin"] == op["geometria"]


def test_api_tramo_manual_y_validacion():
    inicial = {"tipo": "medicion_imagen", "vialidades": [{"nombre_consultado": "Kino"}]}
    op = {
        "vialidad": "Kino",
        "tipo": "tramo",
        "ancho_m": 7,
        "clase": "concreto",
        "geometria": {
            "type": "LineString",
            "coordinates": [punto(500000)["coordinates"], punto(500020)["coordinates"]],
        },
    }
    c = TestClient(api.app)
    r = c.post("/api/correcciones", json={"resultado": inicial, "operaciones": [op]})
    assert r.status_code == 200, r.text
    assert r.json()["vialidades"][0]["concreto_m2"] == pytest.approx(140)
    op.pop("ancho_m")
    assert c.post("/api/correcciones", json={"resultado": inicial, "operaciones": [op]}).status_code == 422
