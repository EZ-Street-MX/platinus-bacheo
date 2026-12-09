import os
import time

import pytest

from btcintel.alerts import AlertManager
from btcintel.config import Settings
from btcintel.storage import Store


def sig(bias, inten, phase="anticipacion"):
    return {"bias": bias, "intensity": inten, "phase": phase, "pro": [], "contra": [], "context": [], "explanation": "x",
            "stop": 99_000.0, "score": 0.5, "atr": 10, "invalidation": 99_500.0}


def test_alert_dedup_and_rearm(tmp_path):
    cfg = Settings(); cfg.paper_enabled = False; cfg.alert_min_intensity = 40
    am = AlertManager(cfg, Store(tmp_path / "a.sqlite", "test"))
    t = 1_000_000
    assert len(am.evaluate(t, 100_000, {"5m": sig("alcista", 60)}, {})) == 1
    for k in range(1, 30):                     # misma condición sostenida: no repite
        assert am.evaluate(t + k * 1000, 100_000, {"5m": sig("alcista", 65)}, {}) == []
    am.evaluate(t + 40_000, 100_000, {"5m": sig("neutral", 5)}, {})     # se rearma
    assert am.evaluate(t + 50_000, 100_000, {"5m": sig("alcista", 60)}, {}) == []   # pero respeta enfriamiento
    assert len(am.evaluate(t + 1_000_000, 100_000, {"5m": sig("alcista", 60)}, {})) == 1
    assert len(am.evaluate(t + 1_001_000, 100_000, {"5m": sig("bajista", 60)}, {})) == 1  # cambio de dirección


def test_store_refuses_mixing_sources(tmp_path):
    Store(tmp_path / "x.sqlite", "binance")
    with pytest.raises(RuntimeError):
        Store(tmp_path / "x.sqlite", "sim")


def test_server_sim_smoke(tmp_path, monkeypatch):
    monkeypatch.setenv("BTCI_MODE", "sim")
    monkeypatch.setenv("BTCI_DB", str(tmp_path / "s.sqlite"))
    from fastapi.testclient import TestClient
    from btcintel.server import create_app
    with TestClient(create_app(Settings())) as c:
        time.sleep(3)
        h = c.get("/api/health").json()
        assert h["mode"] == "sim" and h["price"] > 0
        assert len(c.get("/api/candles?tf=1m").json()) > 100
        s = c.get("/api/snapshot").json()
        assert set(s["signals"]) == {"30s", "1m", "5m", "15m", "1h", "4h", "1d"}   # 4h y 1d añadidos para el estilo largo
        with c.websocket_connect("/ws") as ws:
            assert ws.receive_json()["type"] == "snapshot"
            types = {ws.receive_json()["type"] for _ in range(12)}
            assert "live" in types and "book" in types
        assert c.get("/").status_code == 200


def test_server_without_network_does_not_crash(tmp_path, monkeypatch):
    """Modo real sin acceso a Binance: la API responde (precio null) y las conexiones aparecen caídas."""
    monkeypatch.setenv("BTCI_MODE", "binance")
    monkeypatch.setenv("BTCI_DB", str(tmp_path / "r.sqlite"))
    monkeypatch.setenv("BTCI_FUT_REST", "http://127.0.0.1:9")
    monkeypatch.setenv("BTCI_FUT_WS_MARKET", "ws://127.0.0.1:9")
    monkeypatch.setenv("BTCI_FUT_WS_PUBLIC", "ws://127.0.0.1:9")
    monkeypatch.setenv("BTCI_BYBIT_WS", "ws://127.0.0.1:9")
    from fastapi.testclient import TestClient
    from btcintel.server import create_app
    with TestClient(create_app(Settings())) as c:
        time.sleep(2.5)
        h = c.get("/api/health").json()
        assert h["price"] is None
        assert any(not f["connected"] for f in h["feeds"])
        assert c.get("/api/snapshot").status_code == 200


def test_token_required_from_network_but_not_from_own_pc(tmp_path):
    import asyncio

    import httpx

    from btcintel.config import Settings
    from btcintel.server import create_app
    cfg = Settings()
    cfg.mode, cfg.db_path, cfg.access_token = "sim", tmp_path / "t.sqlite", "secreto123"
    app = create_app(cfg)

    async def go(client_ip, host, url="/api/calibration"):
        tr = httpx.ASGITransport(app=app, client=(client_ip, 5555))
        async with httpx.AsyncClient(transport=tr, base_url=f"http://{host}") as c:
            return (await c.get(url)).status_code

    assert asyncio.run(go("127.0.0.1", "127.0.0.1:8000")) == 200          # tu propia computadora
    assert asyncio.run(go("192.168.1.50", "192.168.1.10:8000")) == 401    # otro equipo sin contraseña
    assert asyncio.run(go("192.168.1.50", "192.168.1.10:8000", "/api/calibration?token=secreto123")) == 200
    assert asyncio.run(go("127.0.0.1", "evil.example:8000")) == 401       # DNS rebinding: Host ajeno
