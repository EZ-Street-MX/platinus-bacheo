from btcintel.advisor import Advisor, load_validation
from btcintel.config import Settings
from btcintel.storage import Store


def S(score, bias=None, phase="formandose", stop=None, moved=0.5, price=100_000.0, atr=300.0, res=None, sup=None):
    bias = bias or ("alcista" if score > 0.15 else "bajista" if score < -0.15 else "neutral")
    if stop is None and bias != "neutral":
        stop = price - 400 if bias == "alcista" else price + 400
    return {"score": score, "bias": bias, "intensity": int(abs(score) * 100), "phase": phase, "stop": stop, "atr": atr,
            "moved_atr": moved, "pro": [{"key": "flujo_agresivo", "dir": 1 if score > 0 else -1, "text": "t", "kind": "anticipa", "strength": 1}],
            "contra": [], "context": [], "levels": {"supports": sup or [], "resistances": res or []}}


def mk(tmp_path):
    cfg = Settings()
    # Estos casos se escribieron para el estilo intradía; el predeterminado ahora es "swing" (1–5 %), ver tests/test_prefs.py
    return Advisor(cfg, Store(tmp_path / "adv.sqlite", "test"), prefs={"estilo": "intradia", "frecuencia": "normal"})


def sigs(v5, v15, v1h, **kw):
    return {"1m": S(v5), "5m": S(v5, **kw), "15m": S(v15), "1h": S(v1h)}


def test_waits_when_mixed(tmp_path):
    a = mk(tmp_path)
    r = a.update(0, 100_000, sigs(0.5, -0.4, 0.1), True, "")
    assert r["action"] in ("ESPERAR", "VIGILAR")


def test_long_with_plan_and_risk_reward(tmp_path):
    a = mk(tmp_path)
    r = a.update(0, 100_000, sigs(0.6, 0.6, 0.4), True, "")
    assert r["action"] == "LONG" and r["state"] == "nueva"
    p = r["plan"]
    assert p["stop"] < p["entry"] < p["tp1"] < p["tp2"] and p["rr"] >= 1.5


def test_no_entry_with_stale_data(tmp_path):
    a = mk(tmp_path)
    r = a.update(0, 100_000, sigs(0.6, 0.6, 0.4), False, "operaciones sin actualizar")
    assert r["action"] != "LONG" and any("retraso" in b for b in r["blocks"])


def test_does_not_chase(tmp_path):
    a = mk(tmp_path)
    r = a.update(0, 100_000, sigs(0.7, 0.7, 0.5, phase="en_curso", moved=3.0), True, "")
    assert r["action"] != "LONG"


def test_stop_breakeven_and_no_flipflop(tmp_path):
    a = mk(tmp_path)
    a.update(0, 100_000, sigs(0.6, 0.6, 0.4), True, "")
    r = a.update(30_000, 100_010, sigs(-0.5, -0.5, -0.3), True, "")    # cambio brusco antes de 3 min: mantiene
    assert r["action"] == "LONG" and r["state"] == "activa"
    r = a.update(60_000, 100_000 + 1.5 * 400 + 1, sigs(0.6, 0.6, 0.4), True, "")   # objetivo 1 => stop a entrada
    assert a.pos["stop"] == a.pos["entry"]
    r = a.update(90_000, 99_990, sigs(0.6, 0.6, 0.4), True, "")       # toca el stop (en entrada)
    assert r["action"] == "SALIR"
    h = a.history()
    assert h["n"] == 1 and h["items"][0]["why"] == "stop"
    r = a.update(100_000, 100_000, sigs(0.6, 0.6, 0.4), True, "")     # enfriamiento tras salir
    assert r["action"] != "LONG"


def test_target_respects_resistance(tmp_path):
    a = mk(tmp_path)
    s = sigs(0.6, 0.6, 0.4)
    s["15m"]["levels"]["resistances"] = [100_800.0]
    r = a.update(0, 100_000, s, True, "")
    assert r["plan"]["tp2"] <= 100_800.0


def test_validation_default_is_not_validated(tmp_path):
    v = load_validation(tmp_path)
    assert v["ok"] is False


def test_refuses_when_fees_eat_the_profit(tmp_path):
    """Stop a 0.15 %: con ~10 bps de comisiones ida y vuelta la relación neta < 1.5 => no entra."""
    a = mk(tmp_path)
    s = sigs(0.6, 0.6, 0.4)
    for h in s:
        s[h]["stop"] = 100_000 - 150
        s[h]["atr"] = 100.0          # ATR chico: el piso de ruido (1 ATR, 3 x costos = 150) no ensancha el stop
    r = a.update(0, 100_000, s, True, "")
    assert r["action"] != "LONG" and any("compensa" in b for b in r["blocks"])


def test_validation_requires_full_assistant_backtest(tmp_path):
    import json
    good = {"n": 200, "neto_medio_bps": 5, "acierto_dir": 0.55}
    (tmp_path / "backtest_report.json").write_text(json.dumps({"fuente": "Binance", "horizontes": {"15m": {"fuera_de_muestra": good}}}))
    assert load_validation(tmp_path)["ok"] is False
    (tmp_path / "backtest_report.json").write_text(json.dumps({"fuente": "Binance", "asistente": {
        "fuera_de_muestra": good, "comparacion": {"p_valor_vs_aleatorio": 0.01}}}))
    assert load_validation(tmp_path)["ok"] is True


def test_exit_stays_visible_and_stale_data_warns_with_position(tmp_path):
    a = mk(tmp_path)
    a.update(0, 100_000, sigs(0.6, 0.6, 0.4), True, "")
    r = a.update(10_000, 100_000, sigs(0.6, 0.6, 0.4), False, "operaciones sin actualizar")
    assert r["state"] == "sin_datos" and "stop" in r["headline"]
    a.update(20_000, 99_500, sigs(0.6, 0.6, 0.4), True, "")              # toca el stop
    r = a.update(80_000, 99_600, sigs(0.0, 0.0, 0.0), True, "")
    assert r["action"] == "SALIR"                                         # sigue visible 1 min después
    r = a.update(20_000 + 6 * 60_000, 99_600, sigs(0.0, 0.0, 0.0), True, "")
    assert r["action"] != "SALIR"


def test_restore_keeps_breakeven_and_cooldown(tmp_path):
    a = mk(tmp_path)
    a.update(0, 100_000, sigs(0.6, 0.6, 0.4), True, "")
    a.update(60_000, 100_000 + 1.5 * 400 + 1, sigs(0.6, 0.6, 0.4), True, "")
    b = Advisor(a.cfg, a.store, prefs=a.prefs)                                          # reinicio
    assert b.pos["be"] is True
    b.update(90_000, 99_990, sigs(0.6, 0.6, 0.4), True, "")
    c = Advisor(a.cfg, a.store, prefs=a.prefs)
    assert c.last_exit_ms == 90_000
