import pytest
from fastapi.testclient import TestClient

from platinus import auth
from platinus.api import app


@pytest.fixture
def cli(monkeypatch):
    auth._fallos.clear()
    return TestClient(app, follow_redirects=False)


def test_sin_variable_acceso_libre(cli, monkeypatch):
    monkeypatch.delenv("PLATINUS_PASSWORD", raising=False)
    assert cli.get("/api/proyectos").status_code == 200
    r = cli.get("/api/health")
    assert r.headers["X-Frame-Options"] == "SAMEORIGIN"


def test_con_variable_requiere_sesion(cli, monkeypatch):
    monkeypatch.setenv("PLATINUS_PASSWORD", "clave")
    assert cli.get("/api/proyectos").status_code == 401
    r = cli.get("/")
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert cli.get("/api/health").status_code == 200
    assert "PLATINUS" in cli.get("/login").text


def test_login_y_logout(cli, monkeypatch):
    monkeypatch.setenv("PLATINUS_PASSWORD", "clave")
    assert cli.post("/login", data={"password": "mala"}).status_code == 401
    r = cli.post("/login", data={"password": "clave"}, headers={"X-Forwarded-Proto": "https"})
    assert r.status_code == 303
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=lax" in sc and "secure" in sc
    cli.cookies.set(auth.COOKIE, r.cookies[auth.COOKIE])
    assert cli.get("/api/proyectos").status_code == 200
    assert cli.get("/logout").status_code == 303
    cli.cookies.clear()
    assert cli.get("/api/proyectos").status_code == 401


def test_cookie_falsificada_rechazada(cli, monkeypatch):
    monkeypatch.setenv("PLATINUS_PASSWORD", "clave")
    cli.cookies.set(auth.COOKIE, "9999999999.deadbeef")
    assert cli.get("/api/proyectos").status_code == 401


def test_basic(cli, monkeypatch):
    monkeypatch.setenv("PLATINUS_PASSWORD", "clave")
    assert cli.get("/api/proyectos", auth=("u", "clave")).status_code == 200
    assert cli.get("/api/proyectos", auth=("u", "mala")).status_code == 401


def test_limite_intentos(cli, monkeypatch):
    monkeypatch.setenv("PLATINUS_PASSWORD", "clave")
    for _ in range(auth.MAX_INTENTOS):
        assert cli.post("/login", data={"password": "x"}).status_code == 401
    assert cli.post("/login", data={"password": "clave"}).status_code == 429
    assert cli.get("/api/proyectos", auth=("u", "clave")).status_code == 429


def test_peticion_demasiado_grande(cli, monkeypatch):
    monkeypatch.delenv("PLATINUS_PASSWORD", raising=False)
    r = cli.post("/api/analyze", content=b"x", headers={"content-length": str(auth.MAX_BODY_BYTES + 1)})
    assert r.status_code == 413


def test_referrer_policy_permite_mosaicos_osm():
    from fastapi.testclient import TestClient

    from platinus.api import app

    r = TestClient(app).get("/api/health")
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
