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
