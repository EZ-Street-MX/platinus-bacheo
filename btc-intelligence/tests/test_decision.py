"""Fuente única de dirección (decision.py), objetivos adaptativos y tamaño automático."""
import random
import time

import pytest
from btcintel import setup as stp
from btcintel.config import Settings
from btcintel.decision import MIN_HOLD_MS, STEP_MS, DecisionEngine

T0 = (1_800_000_000_000 // STEP_MS) * STEP_MS


def esc(d, px=100_000.0, rr=2.0, tecnico=False):
    risk = 600.0
    return {"id": "principal", "dir": d, "dir_name": "LONG" if d > 0 else "SHORT", "tipo": "ahora", "operable": True,
            "entry": px, "stop": px - d * risk, "tp1": px + d * risk * rr, "tp2": px + d * risk * 3, "rr1": rr,
            "stop_reason": "bajo zona", "tp_reasons": ["máximo previo"], "zona": {"lo": 1, "hi": 2} if tecnico else None,
            "condicion": None, "tecnico": tecnico}


def setup_for(d, px):
    return {"disponible": True, "escenarios": [esc(d, px)]}


def direc(code, inv=None):
    return {"dir": {1: "LONG", -1: "SHORT", 0: "SIN VENTAJA"}[code], "dir_code": code, "reasons": ["motivo"], "invalidation": inv}


def test_noisy_signals_two_hours_few_changes():
    rnd = random.Random(7)
    de = DecisionEngine()
    px, acts, code = 100_000.0, [], 0
    for k in range(2 * 3600):                       # 2 h simuladas, tick de 1 s
        now = T0 + k * 1000
        px += rnd.gauss(0, 8)                        # precio con ruido pero sin tocar stops de 600
        if k % 900 == 0:                             # el sesgo ruidoso cambia al azar cada 15 min
            code = rnd.choice((1, -1, 0))
        adv = {"action": rnd.choice(("LONG", "SHORT", "VIGILAR", "ESPERAR"))}
        v = de.update(now, px, direc(code), adv, lambda c=code, p=px: setup_for(c or 1, p))
        acts.append((now, v["accion"]))
    ch = [(t, b) for (t, a), (_, b) in zip(acts, acts[1:]) if a != b]
    assert len(de.changes) <= 4 and len(ch) <= 4
    for c1, c2 in zip(de.changes, de.changes[1:]):
        assert not (c1["a"] in ("LONG", "SHORT") and c2["a"] in ("LONG", "SHORT") and c1["a"] != c2["a"]
                    and c2["t"] - c1["t"] < MIN_HOLD_MS)


def test_entry_holds_until_stop_and_no_flip():
    de = DecisionEngine()
    v = de.update(T0, 100_000.0, direc(1), {"action": "VIGILAR"}, lambda: setup_for(1, 100_000.0))
    assert v["accion"] == "LONG" and v["fase"] == "entrar" and v["setup"]["entry"] == 100_000.0
    assert v["setup"]["entrada"] == 100_000.0 and v["titular"]
    assert len(v["razones"]) <= 3 and v["cambia_si"]
    # el sesgo se voltea a SHORT 5 min después: la decisión no cambia (sin invalidación por precio)
    v = de.update(T0 + 300_000, 99_900.0, direc(-1), {"action": "SHORT"}, lambda: setup_for(-1, 99_900.0))
    assert v["accion"] == "LONG"
    v = de.update(T0 + 3 * STEP_MS, 99_800.0, direc(-1), {"action": "SHORT"}, lambda: setup_for(-1, 99_800.0))
    assert v["accion"] == "LONG" and v["fase"] == "en_operacion"
    v = de.update(T0 + 3 * STEP_MS + 5000, 99_390.0, direc(-1), None, lambda: setup_for(-1, 99_390.0))   # stop cruzado
    assert v["accion"] == "ESPERAR" and v["fase"] == "salir" and "Stop" in v["razones"][0]
    # no se re-entra (ni en SHORT) antes de 30 min
    v = de.update(T0 + 4 * STEP_MS, 99_390.0, direc(-1), None, lambda: setup_for(-1, 99_390.0))
    assert v["accion"] == "ESPERAR"
    v = de.update(T0 + 3 * STEP_MS + 5000 + 2 * STEP_MS, 99_390.0, direc(-1), None, lambda: setup_for(-1, 99_390.0))
    assert v["accion"] == "SHORT"


def test_advisor_cannot_propose_against_bias_or_without_setup():
    de = DecisionEngine()
    v = de.update(T0, 100_000.0, direc(1), {"action": "SHORT"}, lambda: setup_for(1, 100_000.0))
    assert v["accion"] == "ESPERAR"                 # el asistente ve lo contrario: sin consenso
    de = DecisionEngine()
    v = de.update(T0, 100_000.0, direc(0), {"action": "LONG"}, lambda: setup_for(1, 100_000.0))
    assert v["accion"] == "ESPERAR"                 # SIN VENTAJA y sin setup técnico claro
    de = DecisionEngine()
    s = {"disponible": True, "escenarios": [esc(1, tecnico=True)]}
    assert de.update(T0, 100_000.0, direc(0), {"action": "VIGILAR"}, lambda: s)["accion"] == "LONG"


def test_target_reached_exits_and_expiry():
    de = DecisionEngine()
    de.update(T0, 100_000.0, direc(1), None, lambda: setup_for(1, 100_000.0))
    v = de.update(T0 + 60_000, 101_900.0, direc(1), None, lambda: setup_for(1, 101_900.0))
    assert v["fase"] == "salir" and "Objetivo" in v["razones"][0]
    de = DecisionEngine()
    de.update(T0, 100_000.0, direc(1), None, lambda: setup_for(1, 100_000.0))
    assert de.update(T0 + 73 * 3_600_000, 100_100.0, direc(1), None, lambda: None)["fase"] == "salir"


def test_adaptive_tp_min_in_setup_plan():
    lv = [{"price": 101_000.0, "label": "máx", "src": "swing", "side": "H", "tf": "1h", "strength": 0.8},
          {"price": 99_000.0, "label": "mín", "src": "swing", "side": "L", "tf": "1h", "strength": 0.8}]
    # ATR 1h grande: 0.6 x 2000 = 1200 > 1 % -> el nivel a 1000 ya no sirve de objetivo
    assert not stp.plan("p", 1, 100_000.0, lv, 2000.0)["operable"]
    # ATR chico: un nivel a 0.7 % sirve (sin mínimo fijo de 1 %) si el R:R >= 1.5
    lv2 = lv + [{"price": 100_700.0, "label": "n", "src": "swing", "side": "H", "tf": "1h", "strength": 0.8},
                {"price": 99_600.0, "label": "s", "src": "swing", "side": "L", "tf": "1h", "strength": 0.8}]
    p = stp.plan("p", 1, 100_000.0, lv2, 100.0)
    assert p["operable"] and p["tp1"] >= 100_700.0 and p["tp1_min_pct"] == pytest.approx(0.4)


@pytest.fixture()
def eng(tmp_path, monkeypatch):
    monkeypatch.setenv("BTCI_MODE", "sim")
    from btcintel.engine import Engine
    from btcintel.feeds.sim import SimFeed
    cfg = Settings()
    cfg.db_path = tmp_path / "e.sqlite"
    e = Engine(cfg)
    SimFeed(e, seed=3)._backfill()
    return e


def test_auto_size_with_and_without_account(eng):
    class Acc:
        configured = True
        def public(self):
            return {"status": "ok", "wallet": 1000.0, "available": 900.0}
    eng.account = None
    r = eng.auto_size(100_000.0, 99_000.0, 101_500.0, 102_500.0)
    assert r["ok"] and r["sin_cuenta"] and r["por_cada_usdt"] == 100.0 and r["balance_usdt"] == 100.0
    assert r["perdida_usdt"] <= 1.01 and r["apalancamiento"] <= r["apalancamiento_max_rec"] and r["ganancia_tp1_usdt"] > 0
    eng.account = Acc()
    eng.advisor.prefs["riesgo_pct"] = 0.5
    r2 = eng.auto_size(100_000.0, 99_000.0, 101_500.0, 102_500.0)
    assert r2["ok"] and not r2["sin_cuenta"] and r2["balance_usdt"] == 1000.0 and r2["riesgo_pct"] == 0.5
    assert r2["perdida_usdt"] <= 5.01 and r2["qty"] > 0
    assert r2["margen_usdt"] > 0 and r2["liq"] is not None


def test_decision_setup_matches_prediction_and_snapshot(eng):
    now = int(time.time() * 1000)
    snap = eng.tick()
    assert set(snap["decision"]) >= {"accion", "fase", "desde_ms", "precio_desde", "setup", "razones", "cambia_si"}
    assert "advice" in snap and "direccion" in snap                # compatibilidad
    for code in (1, -1):                                           # fuerza dirección para tener un setup operable
        eng.direction = {**eng.direction, "dir_code": code, "dir": "LONG" if code > 0 else "SHORT"}
        pred = eng.prediction(now)
        p = next((x for x in pred.get("escenarios", []) if x["id"] == "principal" and x["operable"]), None)
        if p:
            break
    if not p:
        pytest.skip("sin setup operable en el histórico sintético")
    de = DecisionEngine()
    v = de.update(now, eng.price, eng.direction, None, lambda: eng._build_setup(now), eng.auto_size_setup)
    assert v["accion"] == ("LONG" if p["dir"] > 0 else "SHORT")
    for k in ("entry", "stop", "tp1", "tp2", "rr1", "stop_reason", "tp_reasons", "tipo", "condicion"):
        assert v["setup"][k] == p[k]
    assert v["setup"]["usdt"]["ok"] and v["setup"]["usdt"]["sin_cuenta"] in (True, False)


def test_api_auto_size_endpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("BTCI_MODE", "sim")
    monkeypatch.setenv("BTCI_DB", str(tmp_path / "s.sqlite"))
    from btcintel.server import create_app
    from fastapi.testclient import TestClient
    with TestClient(create_app(Settings())) as c:
        time.sleep(3.5)
        r = c.get("/api/auto-size").json()
        assert "ok" in r
        if r["ok"]:
            assert r["sin_cuenta"] is False and r["perdida_usdt"] > 0 and r["fuente"] in ("decision", "prediccion")
        assert "decision" in c.get("/api/snapshot").json()
