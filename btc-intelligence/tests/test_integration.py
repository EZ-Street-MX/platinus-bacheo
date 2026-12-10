"""Integración de niveles, liquidaciones estimadas, estructura, diario y grabación de contexto (modo sim)."""
import time

import pytest

from btcintel.config import Settings


@pytest.fixture()
def sim(tmp_path, monkeypatch):
    monkeypatch.setenv("BTCI_MODE", "sim")
    monkeypatch.setenv("BTCI_DB", str(tmp_path / "s.sqlite"))
    from fastapi.testclient import TestClient

    from btcintel.server import create_app
    app = create_app(Settings())
    with TestClient(app) as c:
        time.sleep(3.5)
        yield c, app.state.engine


def test_snapshot_contexto(sim):
    c, e = sim
    ctx = c.get("/api/snapshot").json()["contexto"]
    assert set(ctx) >= {"niveles", "sesion", "next_funding_min", "liquidaciones_estimadas", "icebergs", "estructura"}
    assert 0 < len(ctx["niveles"]) <= 12 and {"price", "label", "strength", "dist_pct"} <= set(ctx["niveles"][0])
    assert ctx["sesion"] in ("Asia", "Europa", "EE.UU.") and 0 <= ctx["next_funding_min"] <= 480
    assert ctx["liquidaciones_estimadas"]["estimado"] is True
    assert set(ctx["estructura"]["por_tf"]) == {"5m", "15m", "1h", "4h"}


def test_api_journal_sim(sim):
    c, _ = sim
    j = c.get("/api/journal").json()
    assert j["ok"] and j["demo"] and j["balance"] == 500.0 and "stats" in j and "mistakes" in j
    r = c.get("/api/risk-size", params={"entry": 100000, "stop": 99000, "balance": 10}).json()
    assert r["ok"] and r["balance_real"] and r["loss_pct"] <= 1.01   # en sim la cuenta DEMO (500) manda sobre el monto


def test_tick_time_and_ctx_recorded(sim):
    _, e = sim
    t0 = time.perf_counter()
    for _ in range(30):
        e.tick()
    avg = (time.perf_counter() - t0) / 30 * 1000
    assert avg < 60, f"tick medio {avg:.1f} ms"
    e._ctx_t["rec"] = 0
    e._ctx_levels = None
    e._ctx_t["niveles"] = 0
    e.tick()
    e.store.flush()
    keys = {r[0] for r in e.store.db.execute("SELECT DISTINCT k FROM ctx WHERE k LIKE 'c\\_%' ESCAPE '\\'")}
    assert {"c_poc_dia_pct", "c_vwap_dia_pct", "c_est_5m", "c_est_4h"} <= keys, keys
