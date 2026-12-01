import threading

import pytest
from fastapi.testclient import TestClient

from platinus import auth, config, overpass
from platinus.api import app


@pytest.fixture
def cli(monkeypatch):
    monkeypatch.setenv("PLATINUS_PASSWORD", "secreta")
    auth._fallos.clear()
    yield TestClient(app)
    auth._fallos.clear()


def test_rotar_xff_no_elude_fuerza_bruta(cli):
    codigos = [
        cli.post("/login", content="password=mala", headers={
            "content-type": "application/x-www-form-urlencoded", "x-forwarded-for": f"10.0.0.{i}"
        }).status_code
        for i in range(auth.MAX_FALLOS_GLOBALES + 5)
    ]
    assert codigos[-1] == 429


def test_chunked_sin_longitud_rechazado(cli):
    r = cli.post("/login", content=iter([b"password=x"]))
    assert r.status_code == 411


def test_cache_overpass_escritura_concurrente(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)
    ruta = tmp_path / "x.json"
    errores = []

    def escribir():
        try:
            for _ in range(30):
                overpass._escribir_cache(ruta, {"a": list(range(500))})
        except Exception as e:  # noqa: BLE001
            errores.append(e)

    hilos = [threading.Thread(target=escribir) for _ in range(8)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert not errores
    assert list(tmp_path.glob("*.tmp")) == []
