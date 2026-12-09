# ruff: noqa: E501
from btcintel import journal as J

M = 60_000
T0 = 1_700_000_000_000


def tr(t, side, price, qty, pnl=0.0, fee=0.0):
    return {"t": T0 + t * M, "side": side, "price": price, "qty": qty, "pnl": pnl, "fee": fee, "fee_asset": "USDT"}


def test_partial_and_flip():
    trades = [tr(0, "BUY", 100, 1, fee=0.1), tr(1, "BUY", 110, 1, fee=0.1),       # largo, entrada media 105
              tr(10, "SELL", 120, 1, pnl=15, fee=0.1),                               # cierre parcial
              tr(20, "SELL", 100, 2, pnl=-10, fee=0.2),                              # cierra 1 y abre corto 1
              tr(30, "BUY", 90, 1, pnl=10, fee=0.1)]
    inc = [{"t": T0 + 5 * M, "type": "FUNDING_FEE", "amount": -0.5}, {"t": T0 + 25 * M, "type": "FUNDING_FEE", "amount": 0.2}]
    t = J.build_trips(trades, inc)
    assert len(t) == 2
    a, b = t
    assert a["side"] == "LONG" and a["entry"] == 105 and a["exit"] == 110 and a["qty"] == 2
    assert a["gross_pnl"] == 10 and abs(a["fees"] - 0.4) < 1e-9 and a["funding"] == -0.5
    assert abs(a["net_pnl"] - (10 - 0.4 - 0.5)) < 1e-9 and a["duration_min"] == 20
    assert b["side"] == "SHORT" and b["entry"] == 100 and b["exit"] == 90 and abs(b["fees"] - 0.2) < 1e-9
    assert abs(b["funding"] - 0.2) < 1e-9


def test_open_trip_ignored_and_r():
    snaps = [{"t": T0 + M, "orders": [{"type": "STOP_MARKET", "side": "SELL", "stopPrice": "95"}]}]
    t = J.build_trips([tr(0, "BUY", 100, 1), tr(5, "SELL", 110, 1, pnl=10), tr(9, "BUY", 100, 1)], None, snaps)
    assert len(t) == 1 and t[0]["had_stop"] is True and t[0]["r"] == 2.0
    assert J.build_trips([tr(0, "BUY", 100, 1), tr(5, "SELL", 110, 1, pnl=10)])[0]["had_stop"] is None


def _trips(pnls, gap=60, dur=10):
    out, t = [], 0
    for p in pnls:
        out += [tr(t, "BUY", 100, 1), tr(t + dur, "SELL", 100 + p, 1, pnl=p)]
        t += gap
    return J.build_trips(out)


def test_stats_small_and_streaks():
    s = J.stats(_trips([10, -5, -5, 20]))
    assert s["n"] == 4 and s["muestra_pequena"] and "pequeña" in s["nota"]
    assert s["pct_ganadoras"] == 50 and s["factor_beneficio"] == 3.0 and s["peor_racha_perdedoras"] == 2
    assert s["ganancia_media"] == 15 and s["perdida_media"] == -5 and s["racha_actual"] == 1
    assert J.stats(_trips([1] * 25))["muestra_pequena"] is False
    assert J.stats([])["n"] == 0


def test_advice_split():
    trips = _trips([10, -5])
    adv = [{"side": "LONG", "open_t": T0 - M, "close_t": T0 + 30 * M}, {"side": "SHORT", "open_t": T0 + 30 * M, "close_t": None}]
    r = J.stats(trips, adv)["vs_asistente"]
    assert r["a_favor"]["pnl"] == 10 and r["en_contra"]["pnl"] == -5 and r["a_favor"]["muestra_pequena"]


def test_revenge_and_nostop():
    trips = _trips([-5, -5, 10], gap=15, dur=5)     # reabre 10 min tras cada pérdida
    m = {x["tipo"] for x in J.mistakes(trips)}
    assert "revancha" in m
    assert "revancha" not in {x["tipo"] for x in J.mistakes(_trips([-5, 5], gap=300))}
    snaps = [{"t": T0 + M, "orders": []}]
    t = J.build_trips([tr(0, "BUY", 100, 1), tr(5, "SELL", 99, 1, pnl=-1)], None, snaps)
    assert "sin_stop" in {x["tipo"] for x in J.mistakes(t)}


def test_fees_and_leverage():
    t = J.build_trips([tr(0, "BUY", 100, 1, fee=4), tr(5, "SELL", 110, 1, pnl=10, fee=4)])
    ms = {x["tipo"] for x in J.mistakes(t, balance=5)}
    assert {"comisiones", "apalancamiento_alto"} <= ms


def test_size_by_risk_costs():
    r = J.size_by_risk(1000, 1, 100_000, 99_000, fee_bps=4, slip_bps=1, max_leverage=10)
    assert r["ok"] and r["side"] == 1 and not r["capped"]
    assert r["loss_usdt"] <= 10.0 and r["loss_usdt"] > 9.8          # incluye costos y no pasa del 1 %
    per = 0.01 + 2 * 5 / 1e4
    assert abs(r["notional"] - 10 / per) < 100_000 * 0.001           # redondeo a 0.001 BTC
    assert r["leverage"] == 1 and r["margin"] == r["notional"]
    s = J.size_by_risk(1000, 1, 100_000, 101_000)
    assert s["side"] == -1


def test_size_by_risk_cap_and_invalid():
    r = J.size_by_risk(1000, 1, 100_000, 99_950, max_leverage=5)     # stop 0,1 %: pediría ×~6,7
    assert r["capped"] and r["notional"] <= 5000 and r["loss_pct"] < 1
    assert J.size_by_risk(1000, 1, 100, 100)["ok"] is False
    assert J.size_by_risk(10, 1, 100_000, 99_000)["ok"] is False      # no alcanza la cantidad mínima


def test_size_by_risk_rejects_nan_inf():
    import math
    from btcintel.journal import size_by_risk
    for e in (math.nan, math.inf):
        assert size_by_risk(100.0, 1.0, e, 1.0, 4, 2)["ok"] is False
