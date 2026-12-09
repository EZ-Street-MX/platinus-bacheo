import numpy as np
import pytest

from btcintel import volmodel as vm


def sim_har(n, beta, windows, seed=1, sd=0.25):
    rng = np.random.default_rng(seed)
    rv = np.full(n, 1e-6)
    w0 = max(windows)
    for t in range(w0, n - 1):
        f = [np.log(rv[t - w + 1:t + 1].mean()) for w in windows]
        rv[t + 1] = np.exp(beta[0] + beta[1] * f[0] + beta[2] * f[1] + beta[3] * f[2] + rng.normal(0, sd))
    return rv


def test_recovers_har_coefficients():
    w = (1, 4, 16)
    beta = [-1.0, 0.4, 0.3, 0.2]
    rv = sim_har(30000, beta, w)
    sl = slice(100, None)
    X, y = vm.har_features(rv, w)[sl], vm.fut_mean(rv, 1)[sl]
    ok = np.isfinite(y)
    fit = vm.fit_har(X[ok], y[ok])
    assert np.allclose(fit["coef"][1:], beta[1:], atol=0.06)


def test_causality():
    b = vm.synthetic_bars(60 * 24 * 12, seed=3)
    m = 60 * 24 * 8
    cut = {k: v[:m] for k, v in b.items()}
    A, B = vm.block_arrays(cut), vm.block_arrays(b)
    n = len(A["rv"])
    XA, XB = vm.har_features(A["rv"]), vm.har_features(B["rv"])[:n]
    assert np.allclose(XA, XB, equal_nan=True)
    assert np.allclose(vm.ewma_var(A["rv"]), vm.ewma_var(B["rv"])[:n], equal_nan=True)
    assert np.allclose(vm.atr_var(A), vm.atr_var(B)[:n], equal_nan=True)


def test_conformal_coverage_and_usar_false_synthetic():
    b = vm.synthetic_bars(60 * 24 * 40, seed=5)
    res = vm.evaluate(b, datos_reales=False)
    assert res["usar"] is False and "no reales" in res["motivo"]
    for name in vm.HORIZONS:
        o = res["horizontes"][name]["oos"]
        assert abs(o["cobertura"]["b80"] - 0.80) < 0.05
        assert abs(o["cobertura"]["b95"] - 0.95) < 0.04
    assert vm.forecast(b, res, "5m") is None
    fc = vm.forecast(b, res, "15m", force=True)
    assert fc["band80"][0] < fc["move_pct"] * 1.5 and fc["band95"][1] > fc["band80"][1]
    st = vm.stop_from_vol(fc, 100_000, "long", k=2)
    assert abs(st["dist_pct"] - 2 * fc["move_pct"]) < 1e-12 and st["stop"] < 100_000


@pytest.mark.parametrize("second_block_minutes", [range(60, 65), (5, 6, 7, 7, 9), (5, 6, 8, 7, 9)])
def test_gap_duplicate_or_disordered_candle_rejected(second_block_minutes):
    minutes = [*range(5), *second_block_minutes]
    bars = {"t": np.array(minutes) * vm.MINUTE_MS, "c": [100] * 5 + [130] * 5}
    with pytest.raises(ValueError, match="alineadas, ordenadas y contiguas"):
        vm.evaluate(bars, datos_reales=True)


def test_forecast_skips_incomplete_or_gapped_input():
    model = {"usar": True, "horizontes": {"5m": {"usar": True, "modelo": {}, "h_bloques": 1}}}
    no_block = {"t": np.arange(4) * vm.MINUTE_MS, "c": np.full(4, 100)}
    gapped = {"t": np.array([0, 1, 2, 3, 5]) * vm.MINUTE_MS, "c": np.full(5, 100)}
    assert vm.forecast(no_block, model, "5m") is None
    assert vm.forecast(gapped, model, "5m") is None
    report = vm.evaluate(no_block, datos_reales=True)
    assert report["usar"] is False and report["n_bloques"] == 0
