import json

from fastapi.testclient import TestClient

from platinus import api, config, mapa
from scripts import demo_mapa


def _cliente(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.delenv("PLATINUS_MOTOR", raising=False)
    return TestClient(api.app)


def test_resultado_en_cache_sin_recalcular(tmp_path, monkeypatch):
    c = _cliente(tmp_path, monkeypatch)
    assert c.get("/api/mapa/resultado", params={"nombre": "X"}).status_code == 404
    mapa.guardar("Calle X", {"vialidades": [{"nombre_osm": "Calle X"}]})
    r = c.get("/api/mapa/resultado", params={"nombre": "Calle X"})
    assert r.status_code == 200 and r.json()["vialidades"][0]["nombre_osm"] == "Calle X"
    p = {"nombre": "Calle X", "motor": "otro"}
    assert c.get("/api/mapa/resultado", params=p).status_code == 404


def test_mapillary_config_con_y_sin_token(tmp_path, monkeypatch):
    c = _cliente(tmp_path, monkeypatch)
    monkeypatch.delenv("MLY", raising=False)
    assert c.get("/api/mapa/mapillary/config").json() == {"disponible": False, "token": None}
    monkeypatch.setenv("MLY", "MLY|1|abc")
    assert c.get("/api/mapa/mapillary/config").json() == {"disponible": True, "token": "MLY|1|abc"}


def test_versiones_y_demo(tmp_path, monkeypatch):
    c = _cliente(tmp_path, monkeypatch)
    demo_mapa.main()
    info = c.get("/api/mapa/vialidades").json()
    assert info["vialidades"][0]["nombre"] == demo_mapa.NOMBRE
    assert sorted(info["vialidades"][0]["motores"]) == ["anterior", "nuevo"]
    a = c.get("/api/mapa/resultado", params={"nombre": demo_mapa.NOMBRE, "motor": "anterior"}).json()
    assert len(a["vialidades"][0]["geometrias_categorias"]) == 5


def test_etiqueta_segura():
    assert mapa._etiqueta("../Bulevar Kino/ñ") == "bulevar-kino-n"


def _fc_mly(w=8.0):
    # SINTÉTICO: tramos de prueba, no son mediciones reales
    def tramo(x0, ancho, n, fecha):
        geom = {"type": "LineString", "coordinates": [[x0, 29.0], [x0 + 0.00052, 29.0]]}
        props = {"ancho_m": ancho, "ancho_min_m": 7, "ancho_max_m": 9, "fecha_mas_reciente": fecha,
                 "n_fotos": n, "metodo": "imagen", "confianza": 0.8, "modo": "SINTÉTICO"}
        return {"type": "Feature", "geometry": geom, "properties": props}
    fs = [tramo(-111.0, w, 5, "2024-05-01"), tramo(-110.9995, None, 0, None)]
    return {"type": "FeatureCollection", "features": fs}


def test_mapillary_endpoints(tmp_path, monkeypatch):
    c = _cliente(tmp_path, monkeypatch)
    r0 = c.get("/api/mapa/mapillary", params={"via": "Calle X"})
    assert r0.status_code == 200 and r0.json()["features"] == []
    assert c.get("/api/mapa/mapillary", params={"via": "x", "metodo": "otro"}).status_code == 422
    d = tmp_path / "resultados" / "mapillary"
    d.mkdir(parents=True)
    (d / "calle-x.geojson").write_text(json.dumps(_fc_mly()))
    (d / "calle-x_3d.geojson").write_text(json.dumps(_fc_mly(9.0)))
    vias = c.get("/api/mapa/mapillary/vias").json()["vias"]
    assert vias == [{"via": "calle-x", "metodos": ["imagen", "sfm"]}]
    r = c.get("/api/mapa/mapillary", params={"via": "Calle X", "metodo": "sfm"}).json()
    assert r["features"][0]["properties"]["ancho_m"] == 9.0 and "dif_m" not in r["features"][0]["properties"]


def test_mapillary_ciudad_une_grupos_y_no_toca_las_51(tmp_path, monkeypatch):
    c = _cliente(tmp_path, monkeypatch)
    vacio = c.get("/api/mapa/mapillary/ciudad").json()
    assert vacio["features"] == [] and vacio["ambito"] == "ciudad"
    base = tmp_path / "resultados"
    (base / "mapillary").mkdir(parents=True)
    (base / "mapillary_ciudad").mkdir()
    (base / "mapillary" / "calle-x.geojson").write_text(json.dumps(_fc_mly()))  # SINTÉTICO
    (base / "mapillary_ciudad" / "calle-y.geojson").write_text(json.dumps(_fc_mly(7.0)))
    (base / "mapillary_ciudad" / "sin-nombre-1.geojson").write_text(json.dumps(_fc_mly(5.0)))
    r = c.get("/api/mapa/mapillary/ciudad").json()
    assert r["grupos"] == 2 and [f["properties"]["ancho_m"] for f in r["features"]][::2] == [7.0, 5.0]
    # las 51 siguen listadas aparte y la capa de ciudad no aparece como vía
    assert [v["via"] for v in c.get("/api/mapa/mapillary/vias").json()["vias"]] == ["calle-x"]
    p = c.get("/api/mapa/mapillary", params={"via": "Calle X"}).json()["features"][0]["properties"]
    assert p["ancho_m"] == 8.0


def test_mapillary_comparacion_motor(tmp_path, monkeypatch):
    c = _cliente(tmp_path, monkeypatch)
    d = tmp_path / "resultados" / "mapillary"
    d.mkdir(parents=True)
    (d / "calle-x.geojson").write_text(json.dumps(_fc_mly(8.0)))
    # calzada sintética de ~6 m (en grados: 6 m ≈ 0.0000543° de latitud)
    h = 3.0 / 111320
    a, b = 29.0 - h, 29.0 + h
    anillo = [[-111.001, a], [-110.998, a], [-110.998, b], [-111.001, b], [-111.001, a]]
    calzada = {"type": "Polygon", "coordinates": [anillo]}
    res = {"vialidades": [{"geometrias_categorias": {"medido": calzada}}]}
    mapa.guardar("Calle X", res, "anterior")
    p = c.get("/api/mapa/mapillary", params={"via": "Calle X"}).json()["features"][0]["properties"]
    assert abs(p["ancho_motor_2010_m"] - 6.0) < 0.2 and abs(p["dif_m"] - 2.0) < 0.2
    assert p["motor_comparado"] == "anterior"
