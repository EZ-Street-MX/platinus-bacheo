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
        assert set(s["signals"]) == {"30s", "1m", "5m", "15m", "1h"}
        with c.websocket_connect("/ws") as ws:
            assert ws.receive_json()["type"] == "snapshot"
            types = {ws.receive_json()["type"] for _ in range(12)}
            assert "live" in types and "book" in types
            ws.send_text("ping")
            for _ in range(10):
                if (reply := ws.receive_json())["type"] == "pong":
                    break
            assert reply == {"type": "pong"}
        for path in ("/", "/sw.js", "/static/app.js"):
            response = c.get(path)
            assert response.status_code == 200
            assert response.headers["Cache-Control"] == "no-cache"
        cached = c.get("/static/app.js", headers={"If-None-Match": response.headers["ETag"]})
        assert cached.status_code == 304
        assert cached.headers["Cache-Control"] == "no-cache"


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
