import pytest
from fastapi.testclient import TestClient

from platinus import api

FAKE = {
    "vialidades": [{"nombre_consultado": "X", "neta_asfalto_m2": 10.0, "segmentos": []}],
    "totales": {"neta_asfalto_m2": 10.0},
}


@pytest.fixture
def client(monkeypatch):
    calls = []

    def fake(nombres, seg_m=100, ancho_carril_m=None, overrides=None):
        calls.append((nombres, seg_m, ancho_carril_m, overrides))
        return FAKE

    monkeypatch.setattr(api, "analyze", fake)
    c = TestClient(api.app)
    c.calls = calls
    return c


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_analyze_ok(client):
    r = client.post(
        "/api/analyze", json={"nombres": [" Bulevar Solidaridad "], "seg_m": 500, "overrides": {"a-1": 8.5}}
    )
    assert r.status_code == 200 and r.json() == FAKE
    assert client.calls[0] == (["Bulevar Solidaridad"], 500, None, {"a-1": 8.5})


@pytest.mark.parametrize(
    "body",
    [
        {"nombres": []},
        {"nombres": ["a"] * 51},
        {"nombres": ["a" * 121]},
        {"nombres": ["a\x00b"]},
        {"nombres": ["  "]},
        {"nombres": ["a"], "seg_m": 250},
        {"nombres": ["a"], "ancho_carril_m": -1},
        {"nombres": ["a"], "overrides": {"s": 0}},
    ],
)
def test_validacion(client, body):
    assert client.post("/api/analyze", json=body).status_code == 422
    assert not client.calls


def test_error_motor(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("overpass caído")

    monkeypatch.setattr(api, "analyze", boom)
    r = client.post("/api/analyze", json={"nombres": ["a"]})
    assert r.status_code == 502 and "overpass" in r.json()["detail"]


def _escribe(res, ruta):
    ruta.write_text("a,b\n1,2\n")


def test_export_formatos(client, monkeypatch):
    monkeypatch.setattr(api, "_find", lambda m, n: _escribe)
    r = client.post("/api/export/csv", json={"nombres": ["x"]})
    assert r.status_code == 200 and b"a,b" in r.content
    assert "attachment" in r.headers["content-disposition"]
    r = client.post("/api/export/geojson", json={"resultado": FAKE})
    assert r.status_code == 200 and len(client.calls) == 1  # resultado dado: no recalcula


def test_export_errores(client, monkeypatch):
    assert client.post("/api/export/pdf", json={"nombres": ["x"]}).status_code == 404
    monkeypatch.setattr(api, "_find", lambda m, n: None)
    assert client.post("/api/export/kml", json={"nombres": ["x"]}).status_code == 501
    monkeypatch.setattr(api, "_find", lambda m, n: lambda r: b"")
    assert client.post("/api/export/csv", json={}).status_code == 422


def test_static_index():
    r = TestClient(api.app).get("/")
    assert r.status_code == 200 and "PLATINUS" in r.text
