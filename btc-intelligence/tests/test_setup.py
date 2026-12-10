import numpy as np

from btcintel.setup import EXPIRA_MS, build_setup, evaluate_row, stats

H = 3_600_000


def _series(anchors, hl=20.0):
    """Cierres lineales por tramos entre (hora, precio); alto/bajo = cierre ± hl. Swings en los vértices."""
    xs, ys = zip(*anchors)
    n = xs[-1] + 1
    c = np.interp(np.arange(n), xs, ys)
    t = np.arange(n, dtype=float) * H
    return {"t": t, "o": np.r_[c[0], c[:-1]], "h": c + hl, "l": c - hl, "c": c, "v": np.ones(n), "bv": np.ones(n) / 2}, (n + 1) * H


UP = [(0, 44000), (80, 48200), (92, 46850), (99, 47100)]
LONG = {"dir": "LONG", "dir_code": 1}


def test_long_stop_under_swing_and_tp_at_previous_high():
    a, now = _series(UP)
    key = [{"price": 49100.0, "kind": "high", "label": "Máx día ant", "strength": 0.4}]
    s = build_setup(LONG, {"1h": a}, 47100.0, now, key)
    e = s["escenarios"][0]
    assert s["principal"] == "principal" and e["operable"] and e["tipo"] == "ahora" and e["entry"] == 47100.0
    assert 46_790 < e["stop"] < 46_830                        # bajo el mínimo (46,830) con margen 0.25 x ATR
    assert abs(e["tp1"] - 48_220) < 1 and e["rr1"] >= 1.5 and e["tp1_dist_pct"] >= 1
    assert e["tp2"] == 49100.0 and "máximo de ayer" in e["tp_reasons"][1] and e["tp2_dist_pct"] <= 5
    assert 0.5 <= -e["stop_dist_pct"] <= 3 and "mínimo de" in e["stop_reason"]
    assert any("no es asesoría" in x for x in s["texto"])


def test_no_room_means_no_trade():
    a, now = _series([(0, 44000), (80, 48200), (92, 46850), (99, 48000)])
    e = build_setup(LONG, {"1h": a}, 48000.0, now, [])["escenarios"][0]
    assert not e["operable"] and "no hay recorrido suficiente" in e["motivo"] and e["stop"] is None and e["tp1"] is None


def test_sin_ventaja_two_conditional_scenarios():
    a, now = _series(UP)
    s = build_setup({"dir": "SIN VENTAJA", "dir_code": 0}, {"1h": a}, 47100.0, now, [])
    assert s["sin_ventaja"] and s["principal"] is None
    lo, sh = s["escenarios"]
    assert (lo["id"], lo["dir"], lo["tipo"]) == ("long_si_rompe", 1, "si rompe") and abs(lo["trigger"] - 48_220) < 1
    assert (sh["id"], sh["dir"]) == ("short_si_pierde", -1) and abs(sh["trigger"] - 46_830) < 1
    assert "si rompe y cierra 1h por encima de" in lo["condicion"]


def _bars(hl, step=900_000):
    return {"t": np.arange(len(hl)) * float(step), "h": np.array([x[0] for x in hl], float), "l": np.array([x[1] for x in hl], float)}


ROW = {"t": 0, "dir": 1, "tipo": "ahora", "trigger": None, "stop": 98.0, "tp1": 102.0, "tp2": 104.0}


def test_evaluation_results():
    flat = (100.5, 99.5)
    r = evaluate_row(ROW, _bars([flat, (102.5, 100), (101, 97.9)]), 10**9)
    assert r["result"] == "tp1" and r["status"] == "cerrada"                 # tp1 antes que stop
    r = evaluate_row(ROW, _bars([flat, (102.5, 100), (104.5, 101)]), 10**9)
    assert r["result"] == "tp2"
    r = evaluate_row(ROW, _bars([flat, (101, 97.5), (103, 100)]), 10**9)
    assert r["result"] == "stop"                                              # stop antes
    r = evaluate_row(ROW, _bars([flat, (103, 97.5)]), 10**9)
    assert r["result"] == "stop"                                              # misma vela: cuenta el stop (pesimista)
    r = evaluate_row(ROW, _bars([flat, flat]), EXPIRA_MS - 1)
    assert r["status"] == "abierta" and r["result"] is None
    r = evaluate_row(ROW, _bars([flat, flat]), EXPIRA_MS)
    assert r["status"] == "cerrada" and r["result"] == "expira"
    cond = {**ROW, "tipo": "si rompe", "trigger": 101.0}
    assert evaluate_row(cond, _bars([flat, flat]), EXPIRA_MS)["result"] == "sin_entrada"
    r = evaluate_row(cond, _bars([flat, (101.2, 100), (102.5, 100.5)]), 10**9)
    assert r["result"] == "tp1" and r["entry_t"] == 900_000


def test_stats():
    rows = [{"scenario": "principal", "result": "tp1", "status": "cerrada"}, {"scenario": "principal", "result": "stop", "status": "cerrada"},
            {"scenario": "long_si_rompe", "result": "tp2", "status": "cerrada"}, {"scenario": "principal", "result": None, "status": "abierta"},
            {"scenario": "short_si_pierde", "result": "sin_entrada", "status": "cerrada"}]
    s = stats(rows)
    assert (s["n"], s["aciertos"], s["pendientes"], s["sin_entrada"]) == (3, 2, 1, 1)
    assert s["por_escenario"]["principal"] == {"n": 2, "aciertos": 1} and s["texto"] == "2 de 3 predicciones llegaron al objetivo"
    assert stats([])["texto"] == "aún sin historial"


def _z(lo, hi):
    return {"price": lo, "label": "zona de demanda 1h", "strength": 0.4, "src": "zone", "side": "L", "tf": "1h", "lo": lo, "hi": hi, "t": 0}


MAXP = {"price": 47900.0, "label": "máximo de 4h", "strength": 0.6, "src": "swing", "side": "H", "tf": "4h"}


def test_stop_behind_near_zone_and_wait_for_pullback_when_far():
    from btcintel.setup import plan
    e = plan("principal", 1, 47_000.0, [_z(46_850, 46_950), MAXP], 100.0)
    assert e["operable"] and e["tipo"] == "ahora" and abs(e["stop"] - 46_835) < 1e-6 and e["zona"]["lo"] == 46_850
    assert e["tp1"] == 47_900.0 and e["rr1"] >= 2 and "la zona de demanda 1h" in e["stop_reason"]
    f = plan("principal", 1, 47_500.0, [_z(46_600, 46_700), MAXP], 100.0)      # zona a 1.7 %: entrada límite en su borde
    assert f["operable"] and f["tipo"] == "retroceso" and f["entry"] == 46_700.0 and f["trigger"] == 46_700.0
    assert abs(f["stop"] - 46_559.9) < 0.01 and f["tp1"] == 47_900.0
    row = {"t": 0, "dir": 1, "tipo": "retroceso", "trigger": 46_700.0, "stop": f["stop"], "tp1": 47_900.0, "tp2": None}
    assert evaluate_row(row, _bars([(47_500, 47_400), (47_000, 46_650), (47_950, 46_900)]), 10**9)["result"] == "tp1"
    assert evaluate_row(row, _bars([(47_500, 47_400), (47_600, 47_300)]), EXPIRA_MS)["result"] == "sin_entrada"


def test_pullback_targets_beyond_current_price():
    from btcintel.setup import plan
    px = 101_000.0
    levels = [  # zona de demanda 2 % abajo, niveles por debajo y por encima del precio actual
        {"price": 98_900.0, "lo": 98_700.0, "hi": 98_980.0, "side": "L", "src": "zone", "label": "zona de demanda 1h",
         "strength": 1.0, "t": 0, "tf": "1h"},
        {"price": 100_200.0, "side": "H", "src": "lvl", "label": "VAL de hoy", "strength": 1.0},
        {"price": 102_300.0, "side": "H", "src": "swing", "label": "máximo previo 1h", "strength": 1.0},
    ]
    p = plan("t", 1, px, levels, atr1h=400.0)
    if p.get("operable"):
        assert p["tipo"] == "retroceso" and p["tp1"] > px          # nunca un objetivo por debajo del precio actual
