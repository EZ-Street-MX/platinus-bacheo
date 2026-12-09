"""Preferencias (estilo/frecuencia), escalas por estilo, objetivo por niveles y estabilidad de la recomendación."""
import json
import random
import sys

import pytest

from btcintel import prefs as pf
from btcintel.advisor import CONFIRM_MS, Advisor, load_validation
from btcintel.config import Settings
from btcintel.risk import evaluate
from btcintel.storage import Store


def S(score, bias=None, phase="formandose", stop=None, moved=0.5, price=100_000.0, atr=300.0, res=None, sup=None):
    bias = bias or ("alcista" if score > 0.15 else "bajista" if score < -0.15 else "neutral")
    if stop is None and bias != "neutral":
        stop = price - 400 if bias == "alcista" else price + 400
    return {"score": score, "bias": bias, "intensity": int(abs(score) * 100), "phase": phase, "stop": stop, "atr": atr,
            "moved_atr": moved, "pro": [{"key": "flujo_agresivo", "dir": 1 if score > 0 else -1, "text": "t", "kind": "anticipa", "strength": 1}],
            "contra": [], "context": [], "levels": {"supports": sup or [], "resistances": res or []}}


def adv(tmp_path, estilo, frecuencia="normal", path=None):
    return Advisor(Settings(), Store(tmp_path / f"{estilo}{frecuencia}.sqlite", "test"),
                   prefs={"estilo": estilo, "frecuencia": frecuencia}, prefs_path=path)


def all_sigs(score, atr4h=500.0, price=100_000.0):
    """Señales de todos los horizontes; el ATR crece con la temporalidad (como en la realidad)."""
    atr = {"1m": 100.0, "5m": 200.0, "15m": 300.0, "1h": 400.0, "4h": atr4h, "1d": 900.0}
    return {h: S(score, atr=a, price=price, stop=price - a * 1.5) for h, a in atr.items()}


# ---------- persistencia y validación ----------
def test_prefs_persist_and_validate(tmp_path):
    p = tmp_path / "prefs.json"
    assert pf.load(p) == {"estilo": "swing", "frecuencia": "normal", "riesgo_pct": 1.0}      # valores por defecto
    pf.save(p, {"estilo": "scalp", "frecuencia": "activo"})
    assert json.loads(p.read_text()) == {"estilo": "scalp", "frecuencia": "activo", "riesgo_pct": 1.0}
    assert pf.load(p) == {"estilo": "scalp", "frecuencia": "activo", "riesgo_pct": 1.0}
    for bad in ({"estilo": "x"}, {"frecuencia": 3}, {"api_key": "abc"}, [], "swing"):
        with pytest.raises(ValueError):
            pf.validate(bad)
    p.write_text("{no es json")
    assert pf.load(p) == pf.DEFAULT


def test_advisor_rereads_prefs_file(tmp_path):
    p = tmp_path / "prefs.json"
    a = adv(tmp_path, "swing", path=p)
    a.prefs_path = p
    pf.save(p, {"estilo": "scalp", "frecuencia": "activo"})
    a.update(0, 100_000, all_sigs(0.0), True, "")
    assert a.prefs == {"estilo": "scalp", "frecuencia": "activo", "riesgo_pct": 1.0} and a.enter == 0.22


def test_api_prefs(tmp_path, monkeypatch):
    monkeypatch.setenv("BTCI_MODE", "sim")
    from fastapi.testclient import TestClient

    from btcintel.server import create_app
    monkeypatch.setenv("BTCI_DB", str(tmp_path / "sim.sqlite"))
    cfg = Settings()
    with TestClient(create_app(cfg)) as c:
        assert c.get("/api/prefs").json()["estilo"] == "swing"
        assert c.post("/api/prefs", json={"estilo": "scalp", "frecuencia": "activo"}).status_code == 200
        assert c.get("/api/prefs").json()["frecuencia"] == "activo"
        assert json.loads((tmp_path / "prefs.json").read_text()) == {"estilo": "scalp", "frecuencia": "activo", "riesgo_pct": 1.0}
        assert c.post("/api/prefs", json={"estilo": "otro"}).status_code == 400
        assert c.post("/api/prefs", json={"riesgo_pct": 5}).status_code == 400
        assert c.post("/api/prefs", json={"riesgo_pct": 0.5}).json()["riesgo_pct"] == 0.5
        assert c.get("/api/prefs").json()["estilo"] == "scalp"      # POST parcial conserva el resto
        assert c.post("/api/prefs", json={"clave": "secreta"}).status_code == 400
        assert c.post("/api/prefs", content=b"nope").status_code == 400
        assert c.get("/api/advisor").json()["current"].get("prefs", {}).get("estilo") in ("scalp", None)


# ---------- escala por estilo ----------
def test_style_scale_swing_gt_intradia_gt_scalp(tmp_path):
    out = {}
    for e in ("scalp", "intradia", "swing"):
        r = adv(tmp_path, e, "activo").update(0, 100_000, all_sigs(0.6), True, "")
        assert r["action"] == "LONG", (e, r["blocks"])
        out[e] = r["plan"]
    risk = {e: p["entry"] - p["stop"] for e, p in out.items()}
    tp2 = {e: p["tp2"] - p["entry"] for e, p in out.items()}
    assert risk["swing"] > risk["intradia"] > risk["scalp"]
    assert tp2["swing"] > tp2["intradia"] > tp2["scalp"]
    assert tp2["swing"] >= 1_000 and out["swing"]["tp1"] - 100_000 >= 1_000      # estilo largo: >= 1 % del precio
    assert tp2["swing"] <= 5_000
    for p in out.values():
        assert p["stop"] < p["entry"] < p["tp1"] <= p["tp2"]


def test_tp1_floor_is_adaptive_not_fixed_1pct(tmp_path):
    """Sin mínimo fijo de 1 %: tp1 >= max(4 x costos ida y vuelta, 0.6 x ATR)."""
    a = adv(tmp_path, "swing", "activo")
    t = a.targets(100_000.0, 1, 300.0, {"atr": 100.0, "levels": {}})
    assert t["tp1"] - 100_000 == pytest.approx(450.0)      # 1.5 R; el piso adaptativo (400 = 4 x 10 bps) no lo supera
    t = a.targets(100_000.0, 1, 100.0, {"atr": 100.0, "levels": {}})
    assert t["tp1"] - 100_000 == pytest.approx(400.0) and t["tp1_min_pct"] == pytest.approx(0.4)


def test_min_stop_distance_is_noise_floor(tmp_path):
    """Un stop pegado se ensancha a >= 1 ATR del estilo (no entra y toca el stop en el mismo tick)."""
    a = adv(tmp_path, "intradia", "activo")
    s = all_sigs(0.6)
    for h in s:
        s[h]["stop"] = 99_990.0
        s[h]["atr"] = 300.0
    r = a.update(0, 100_000, s, True, "")
    assert r["action"] == "LONG" and r["plan"]["entry"] - r["plan"]["stop"] >= 300
    assert a.update(1_000, 100_000, s, True, "")["state"] == "activa"


# ---------- frecuencia ----------
def test_frequency_thresholds(tmp_path):
    s = {h: S(0.25) for h in ("1m", "5m", "15m", "1h")}
    assert adv(tmp_path, "intradia", "activo").update(0, 100_000, s, True, "")["action"] == "LONG"
    assert adv(tmp_path, "intradia", "conservador").update(0, 100_000, s, True, "")["action"] != "LONG"


# ---------- objetivo por niveles ----------
def test_tp2_uses_strong_level(tmp_path):
    a = adv(tmp_path, "intradia", "activo")
    ctx = {"niveles": [{"price": 101_250.0, "kind": "high", "label": "Máx día ant", "strength": 0.6},
                       {"price": 100_900.0, "kind": "high", "label": "Máx semana", "strength": 0.3}]}
    r = a.update(0, 100_000, all_sigs(0.6), True, "", ctx)
    assert r["action"] == "LONG" and r["plan"]["tp2"] == 101_250.0
    assert "máximo de ayer 101,250" in r["reason"]
    # nivel fuera del rango 2R–6R o débil: se ignora; imán de liquidación sí cuenta
    b = adv(tmp_path, "scalp", "activo")
    far = {"niveles": [{"price": 130_000.0, "kind": "high", "label": "Máx mes", "strength": 0.9}],
           "liq": {"up": [{"price": 101_000.0, "usd": 8e6}], "down": []}}
    r = b.update(0, 100_000, all_sigs(0.6), True, "", far)
    assert r["plan"]["tp2"] == 101_000.0 and "imán" in r["plan"]["tp2_nota"]


# ---------- estabilidad (queja: "me dices que entre y un segundo después lo quitas") ----------
def test_entry_never_disappears_and_vigilar_does_not_flip(tmp_path):
    rnd = random.Random(5)
    a = adv(tmp_path, "intradia", "normal")
    hist, t = [], 0
    for _ in range(1200):                       # 20 min, 1 s por paso, ruido alrededor del umbral
        t += 1_000
        v = 0.28 + rnd.gauss(0, 0.08) * (1 if t < 600_000 else -1.5) + (0.0 if t < 600_000 else -0.28)
        s = {h: S(v) for h in ("1m", "5m", "15m", "1h")}
        r = a.update(t, 100_000, s, True, "")
        hist.append((t, r["action"], r.get("dir"), r.get("state")))
    n_ent = sum(1 for h in hist if h[3] == "nueva")
    assert n_ent >= 1
    for (t0, a0, d0, st0), (t1, a1, d1, st1) in zip(hist, hist[1:]):
        if a0 in ("LONG", "SHORT"):             # una posición abierta solo pasa a SALIR (con motivo), nunca a ESPERAR/VIGILAR
            assert a1 in (a0, "SALIR"), (t0, a0, a1)
    last_flip = None
    vig = [h for h in hist if h[1] == "VIGILAR"]
    for h0, h1 in zip(vig, vig[1:]):
        if h0[2] != h1[2]:
            assert last_flip is None or h1[0] - last_flip >= CONFIRM_MS
            last_flip = h1[0]


def test_exit_shown_five_minutes_with_reason(tmp_path):
    a = adv(tmp_path, "intradia", "normal")
    a.update(0, 100_000, all_sigs(0.6), True, "")
    r = a.update(10_000, 99_000, all_sigs(0.6), True, "")
    assert r["action"] == "SALIR" and "stop" in r["reason"]
    assert a.update(200_000, 99_000, all_sigs(0.0), True, "")["action"] == "SALIR"
    assert a.update(400_000, 99_000, all_sigs(0.0), True, "")["action"] != "SALIR"


# ---------- apalancamiento con stops anchos ----------
def test_wide_stop_lowers_leverage_without_raising_risk():
    narrow = evaluate(100, 5, 1, 100_000, 99_800, 100_300, 100_500)
    wide = evaluate(100, 5, 1, 100_000, 98_500, 101_500, 103_000)
    assert wide["rec_leverage"] < narrow["rec_leverage"]
    lossfrac = lambda r, d: r["rec_leverage"] * (d + 2 * 5e-4 / 10)  # noqa: E731
    assert lossfrac(wide, 0.015) <= 0.10 + 1e-9 and lossfrac(narrow, 0.002) <= 0.10 + 1e-9


# ---------- validación por combinación ----------
def test_validation_applies_to_chosen_combo(tmp_path):
    good = {"n": 200, "neto_medio_bps": 5, "acierto_dir": 0.55}
    bad = {"n": 200, "neto_medio_bps": -5, "acierto_dir": 0.45}
    rep = {"fuente": "Binance", "asistente": {"estilo": "swing", "frecuencia": "normal", "fuera_de_muestra": good,
                                              "comparacion": {"p_valor_vs_aleatorio": 0.01}},
           "asistente_combinaciones": {"swing/normal": {"fuera_de_muestra": good, "comparacion": {"p_valor_vs_aleatorio": 0.01}},
                                       "scalp/activo": {"fuera_de_muestra": bad, "comparacion": {"p_valor_vs_aleatorio": 0.9}}}}
    (tmp_path / "backtest_report.json").write_text(json.dumps(rep))
    assert load_validation(tmp_path, {"estilo": "swing", "frecuencia": "normal"})["ok"] is True
    assert load_validation(tmp_path, {"estilo": "scalp", "frecuencia": "activo"})["ok"] is False
    assert load_validation(tmp_path, {"estilo": "intradia", "frecuencia": "normal"})["ok"] is False   # no probada


# ---------- backtest con estilo (sintético: solo prueba la tubería) ----------
def test_backtest_cli_style_synthetic(tmp_path, monkeypatch):
    import btcintel.backtest.__main__ as bm
    from btcintel.backtest.__main__ import main
    full = bm.synthetic
    monkeypatch.setattr(bm, "synthetic", lambda n, seed=7: full(min(n, 6000), seed))   # prueba rápida de la tubería
    out = tmp_path / "rep.json"
    monkeypatch.setattr(sys, "argv", ["bt", "--synthetic", "--horizons", "--asistente", "--estilo", "scalp",
                                      "--frecuencia", "activo", "--workers", "1", "--out", str(out)])
    main()
    rep = json.loads(out.read_text())
    assert "SINTÉTICO" in rep["fuente"] and rep["asistente"]["estilo"] == "scalp" and rep["asistente"]["frecuencia"] == "activo"
    assert rep["asistente"]["paso_min"] == 5


def test_backtest_swing_decides_hourly_and_sweep(tmp_path):
    from btcintel.backtest.__main__ import synthetic
    from btcintel.backtest.assistant_bt import sweep
    bars = synthetic(16_000)
    res = sweep(bars, Settings(), workers=1, n_perm=50, estilos=["swing"])
    assert set(res) == {"swing/conservador", "swing/normal", "swing/activo"}
    r = res["swing/normal"]
    assert r["paso_min"] == 60 and r["estilo"] == "swing"
    assert all(x["pasos_decision"] == r["pasos_decision"] for x in res.values())


# ---------- sesgo direccional en el motor: snapshot, predicción y persistencia ----------
def test_direction_snapshot_prediction_and_persistence(tmp_path, monkeypatch):
    monkeypatch.setenv("BTCI_MODE", "sim")
    import sqlite3
    import time

    from fastapi.testclient import TestClient

    from btcintel.engine import Engine
    from btcintel.server import create_app
    monkeypatch.setenv("BTCI_DB", str(tmp_path / "sim.sqlite"))
    cfg = Settings()
    with TestClient(create_app(cfg)) as c:
        time.sleep(3)
        d = c.get("/api/snapshot").json()["direccion"]
        assert d["dir"] in ("LONG", "SHORT", "SIN VENTAJA") and "estadisticas" in d and d["validado"] is False
        assert "resumen" in d["estadisticas"] and d["estadisticas"]["resumen"]["n"] >= 0
        p = c.get("/api/prediction").json()
        assert p["disponible"] and p["validado_real"] is False and p["escenarios"] and p["texto"]
        cono = p["cono"]                                                # formato anterior, por compatibilidad
        assert cono["validado"] is False and len(cono["linea_central"]) == 25 and len(cono["bandas"]["80"]["hi"]) == 24
        assert p["id"] >= 1
        p2 = c.get("/api/prediction").json()
        assert p2["id"] == p["id"] + len(p["escenarios"])               # cada pulsación guarda sus escenarios
        st = c.get("/api/predictions/stats").json()
        assert st["n"] == 0 and st["texto"] == "aún sin historial" and set(st["por_escenario"]) >= {"principal"}
        n_rows = len(p["escenarios"]) + len(p2["escenarios"])
    db = sqlite3.connect(tmp_path / "sim.sqlite")
    rows = db.execute("SELECT t, price, dir, target, invalidation, scenario FROM predictions ORDER BY id").fetchall()
    assert len(rows) == n_rows and rows[0][5] and rows[0][2] in (-1, 1)
    assert db.execute("SELECT COUNT(*) FROM bias_state").fetchone()[0] == 1
    n_ch = db.execute("SELECT COUNT(*) FROM bias_changes").fetchone()[0]
    db.close()
    e2 = Engine(cfg)                                                    # reinicio: restaura estado y cambios
    assert len(e2.bias.changes) == n_ch and e2.bias.st["dir"] == d["dir_code"]


def test_bias_changes_roundtrip(tmp_path):
    from btcintel.engine import Engine
    cfg = Settings()
    cfg.db_path = tmp_path / "x.sqlite"
    e = Engine(cfg)
    e.store.db.execute("INSERT INTO bias_changes VALUES(?,?,?,?,?)", (1_000, 1, 100_000.0, 0.4, "entrada"))
    e.store.db.execute("INSERT INTO bias_state(k, v) VALUES('st', ?)", (json.dumps({"dir": 1, "since_ms": 1_000}),))
    e.store.db.commit()
    e.store.flush()
    b = Engine(cfg).bias
    assert b.changes[0]["price"] == 100_000.0 and b.st["dir"] == 1 and b.st["since_ms"] == 1_000


def test_horizons_4h_1d_have_backfill_in_sim(tmp_path, monkeypatch):
    monkeypatch.setenv("BTCI_MODE", "sim")
    monkeypatch.setenv("BTCI_DB", str(tmp_path / "sim.sqlite"))
    import time

    from fastapi.testclient import TestClient

    from btcintel.server import create_app
    with TestClient(create_app(Settings())) as c:
        time.sleep(3)
        for tf in ("4h", "1d"):
            r = c.get(f"/api/candles?tf={tf}")
            assert r.status_code == 200
        sg = c.get("/api/snapshot").json()["signals"]
        assert "4h" in sg and "1d" in sg and sg["4h"].get("phase") != "calentando"
