"""Clasificador de régimen (causal, con histéresis) y backtest de pesos por régimen."""
import json
import sys

import numpy as np

from btcintel.backtest import regime_bt
from btcintel.backtest.regime_bt import evaluate_regimes, synthetic_regimes
from btcintel.bars import bars_to_arrays
from btcintel.features import Evidence
from btcintel.regime import REGIMES, adjust, classify, classify_series


def _px(mu, n=5000, seed=1, sd=0.001):
    r = np.random.default_rng(seed)
    return {"c": 100_000 * np.exp(np.cumsum(r.normal(mu, sd, n)))}


def test_trend_is_trend():
    code = classify_series(_px(0.0005))["code"][300:]
    assert np.all(code >= 0)
    assert np.mean(code >= 2) > 0.85
    assert classify(_px(-0.0006, seed=5))["regime"].startswith("tendencia")


def test_noise_is_lateral():
    for seed in (2, 3):
        code = classify_series(_px(0.0, seed=seed))["code"][300:]
        assert np.mean(code < 2) > 0.7


def test_warmup_undefined():
    out = classify(_px(0.0, n=100))
    assert out["regime"] == "indefinido"
    assert set(out) >= {"regime", "trend", "vol_pct"}


def test_causal_prefix_equals_full():
    a = _px(0.0002, n=2500, seed=7)
    full = classify_series(a)
    for cut in (600, 1234, 2000):
        pre = classify_series({"c": a["c"][:cut]})
        assert np.array_equal(pre["code"], full["code"][:cut])
        np.testing.assert_allclose(pre["vol_pct"], full["vol_pct"][:cut], equal_nan=True)
        np.testing.assert_allclose(pre["trend"], full["trend"][:cut], equal_nan=True)
        assert classify({"c": a["c"][:cut]})["regime"] == REGIMES[full["code"][cut - 1]]


def test_hysteresis_reduces_switches_and_respects_dwell():
    a = _px(0.0, n=6000, seed=4)
    hyst = classify_series(a)["code"]
    raw = classify_series(a, {"min_dwell": 1, "q_out": 80.0, "t_out_min": 1.6, "t_out_max": 2.2,
                              "v_in": 0.5, "v_out": 0.5})["code"]
    sw = lambda c: int(np.sum(np.diff(c[300:] >= 2) != 0)) + int(np.sum(np.diff(c[300:] % 2) != 0))
    assert sw(hyst) < 0.6 * sw(raw)
    tr = (hyst[hyst >= 0] >= 2).astype(int)
    runs = np.diff(np.flatnonzero(np.diff(tr) != 0))
    assert len(runs) and runs.min() >= 10           # min_dwell por defecto


def test_planted_regime_effect_detected():
    a = bars_to_arrays(synthetic_regimes(10_000, seed=3, planted=True))
    r = evaluate_regimes(a, 5, cost=0.001, n_perm=1000, datos_reales=True)
    cells = {(c["detector"], c["regimen"]): c["multiplicador"] for c in r["significativas"]}
    flujo = {reg: m for (d, reg), m in cells.items() if d == "flujo_agresivo"}
    assert flujo, cells
    assert all((m < 1) if reg.startswith("lateral") else (m > 1) for reg, m in flujo.items())
    assert r["usar"] is True
    assert r["multiplicadores"]["flujo_agresivo"] == {**{g: 1.0 for g in REGIMES}, **flujo}
    r2 = evaluate_regimes(a, 5, cost=0.001, n_perm=200, datos_reales=False)
    assert r2["usar"] is False                       # sintético nunca se activa


def test_random_walk_not_used():
    a = bars_to_arrays(synthetic_regimes(10_000, seed=4, planted=False))
    r = evaluate_regimes(a, 5, cost=0.001, n_perm=1000, datos_reales=True)
    assert r["celdas_evaluadas"] > 0
    assert r["significativas"] == [] and r["usar"] is False
    assert all(m == 1.0 for d in r["multiplicadores"].values() for m in d.values())


def test_adjust_identity_and_scaling():
    evs = [Evidence("tendencia", 1, 0.5, "confirma", "x", 0.8), Evidence("absorcion", -1, 0.4, "anticipa", "y", 1.2)]
    blk = {"usar": True, "multiplicadores": {"tendencia": {"lateral_vol_alta": 0.0}}}
    assert adjust(evs, "lateral_vol_alta", {}) is evs
    assert adjust(evs, "lateral_vol_alta", {"usar": False, "datos_reales": True, "horizontes": {"5m": blk}}, "5m") is evs
    assert adjust(evs, "lateral_vol_alta", {"usar": True, "datos_reales": False, "horizontes": {"5m": blk}}, "5m") is evs
    w = {"usar": True, "datos_reales": True, "horizontes": {"5m": blk}}
    assert adjust(evs, "indefinido", w, "5m") is evs
    out = adjust(evs, "lateral_vol_alta", w, "5m")
    assert out[0].weight == 0.0 and out[1].weight == 1.2 and evs[0].weight == 0.8
    assert adjust(evs, "tendencia_vol_alta", w, "5m")[0].weight == 0.8


def test_cli_synthetic_writes_unused(tmp_path, monkeypatch):
    out = tmp_path / "rw.json"
    monkeypatch.setattr(sys, "argv", ["regime_bt", "--synthetic", "--perm", "200", "--out", str(out)])
    monkeypatch.setattr(regime_bt, "synthetic_regimes", lambda n: synthetic_regimes(6000, seed=9))
    regime_bt.main()
    rep = json.loads(out.read_text())
    assert rep["datos_reales"] is False and rep["usar"] is False
    assert rep["horizontes"]["5m"]["usar"] is False
