import numpy as np
from btcintel import rangecast as rc, volmodel as vm
from btcintel.research import range_bt as rb


def _blk(n_min=60 * 24 * 600, seed=3):
    return rc.blocks(vm.synthetic_bars(n_min, seed))


def test_extremes_no_lookahead():
    blk = _blk(60 * 24 * 40)
    h = 12
    o = rc.valid_origins(blk, h)
    U, D = rc.future_extremes(blk, o, h)
    i = o[5]
    assert np.isclose(U[5], max(0, np.log(blk["h"][i + 1:i + h + 1].max() / blk["c"][i])))
    # alterar el futuro más allá del horizonte no cambia el origen
    b2 = {k: v.copy() for k, v in blk.items()}
    b2["h"][i + h + 1:] *= 3
    U2, _ = rc.future_extremes(b2, o[:6], h)
    assert np.isclose(U2[5], U[5])


def test_features_causal():
    blk = _blk(60 * 24 * 40)
    X = vm.har_features(blk["rv"])
    rv2 = blk["rv"].copy(); rv2[2000:] *= 5
    assert np.allclose(X[:2000], vm.har_features(rv2)[:2000], equal_nan=True)


def test_coverage_synthetic_and_touch_monotone():
    blk = _blk()
    oos = rb.walk_forward(blk, 48, start_months=6)
    assert oos and abs(oos["cobertura"]["max"] - 0.8) < 0.05 and abs(oos["cobertura"]["min"] - 0.8) < 0.05
    m = rc.fit(rc.dataset(blk, 48))
    s = np.array(m["surv"]["U"])
    assert np.all(np.diff(s) <= 1e-12) and s[0] <= 1
    assert rc.surv(m["surv"]["U"], 0.5) > rc.surv(m["surv"]["U"], 2.0)


def test_forecast_requires_valid_flag():
    bars = vm.synthetic_bars(60 * 24 * 10)
    px = float(bars["c"][-1])
    assert rc.forecast(bars, None, "BTCUSDT", px) is None
    assert rc.forecast(bars, {"datos_reales": False, "simbolos": {}}, "BTCUSDT", px) is None
    m = rc.fit(rc.dataset(_blk(), 12))
    flag = {"datos_reales": True, "simbolos": {"BTCUSDT": {"1h": {"usar": False, "modelo": m}}}}
    assert rc.forecast(bars, flag, "BTCUSDT", px) is None
    flag["simbolos"]["BTCUSDT"]["1h"]["usar"] = True
    r = rc.forecast(bars, flag, "BTCUSDT", px, {"nivel_clave": px * 1.01})
    t = r["horizontes"]["1h"]["toque"]["nivel_clave"]
    assert 0 <= t["prob"] <= 1 and r["horizontes"]["1h"]["max"][0] > px > r["horizontes"]["1h"]["min"][0]


def test_synthetic_never_usar():
    res = rb.evaluate({"S": vm.synthetic_bars(60 * 24 * 300)}, False, start_months=3)
    assert res["usar"] is False and res["datos_reales"] is False
