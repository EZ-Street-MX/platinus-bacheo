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


def test_close_fan_coverage_monotone_and_no_lookahead():
    blk = _blk()
    for h in (1, 6):
        oos = rb.walk_forward(blk, h, start_months=6)
        assert oos and abs(oos["cierre"]["cobertura_80"] - 0.8) < 0.05 and abs(oos["cierre"]["cobertura_50"] - 0.5) < 0.06
        assert oos["cierre"]["mejora_pct"] == oos["cierre"]["mejora_pct"]
    m = rc.fit(rc.dataset(blk, 6))
    assert np.all(np.diff(m["qc"]) > 0)
    # el cierre futuro de un origen solo depende de t+h: alterar más allá no lo cambia
    o = rc.valid_origins(blk, 6)[:8]
    b2 = {k: v.copy() for k, v in blk.items()}; b2["c"][o[5] + 7:] *= 2
    R1 = np.log(blk["c"][o + 6] / blk["c"][o]); R2 = np.log(b2["c"][o + 6] / b2["c"][o])
    assert np.isclose(R1[5], R2[5])


def test_forecast_returns_cierre_prices_ordered():
    bars = vm.synthetic_bars(60 * 24 * 10); px = float(bars["c"][-1])
    flag = {"datos_reales": True, "simbolos": {"BTCUSDT": {"5m": {"usar": True, "modelo": rc.fit(rc.dataset(_blk(), 1))}}}}
    c = rc.forecast(bars, flag, "BTCUSDT", px)["horizontes"]["5m"]["cierre"]
    assert len(c) == 5 and c == sorted(c) and c[0] < px < c[4]


def _flag(h="1h", hb=12):
    return {"datos_reales": True, "simbolos": {"BTCUSDT": {h: {"usar": True, "modelo": rc.fit(rc.dataset(_blk(), hb))}}}}


def test_factor_conformal_solo_en_cierre():
    bars = vm.synthetic_bars(60 * 24 * 10); px = float(bars["c"][-1]); flag = _flag()
    lv = {"n": px * 1.01}
    a = rc.forecast(bars, flag, "BTCUSDT", px, lv)["horizontes"]["1h"]
    b = rc.forecast(bars, flag, "BTCUSDT", px, lv, {"1h": 1.4})["horizontes"]["1h"]
    assert a["max"] == b["max"] and a["min"] == b["min"] and a["toque"] == b["toque"]      # max/min/toque intactos
    assert b["cierre"][4] - b["cierre"][0] > a["cierre"][4] - a["cierre"][0]               # solo se ensancha el cierre
    assert b["factor_ancho"] == 1.4


def test_descarta_vela_1m_en_curso():
    bars = vm.synthetic_bars(60 * 24 * 10); px = float(bars["c"][-1]); flag = _flag("5m", 1)
    n = len(bars["t"])                                    # múltiplo de 5: la última vela cierra un bloque de 5m
    now_closed = int(bars["t"][-1]) + 60_000              # todas cerradas
    ref = rc.forecast(bars, flag, "BTCUSDT", px, now_ms=now_closed)["horizontes"]["5m"]["sigma_pct"]
    # con la última vela todavía en curso (now < cierre) y un valor extremo, la sigma debe ignorarla
    b2 = {k: v.copy() for k, v in bars.items()}
    b2["c"][-1] *= 1.05; b2["h"][-1] = b2["c"][-1]
    s_live = rc.forecast(b2, flag, "BTCUSDT", px, now_ms=now_closed - 30_000)["horizontes"]["5m"]["sigma_pct"]
    s_def = rc.forecast(b2, flag, "BTCUSDT", px)["horizontes"]["5m"]["sigma_pct"]            # sin now_ms: descarta la última
    trunc = {k: v[: n - 5] for k, v in bars.items()}
    s_ok = rc.forecast(trunc, flag, "BTCUSDT", px, now_ms=now_closed)["horizontes"]["5m"]["sigma_pct"]
    assert np.isclose(s_live, s_ok) and np.isclose(s_def, s_ok) and not np.isclose(ref, s_ok)
    s_bad = rc.forecast(b2, flag, "BTCUSDT", px, now_ms=now_closed)["horizontes"]["5m"]["sigma_pct"]
    assert s_bad > s_ok * 1.5                              # si se usara la vela en curso, sigma saltaría


def _con_tramo_plano(bars: dict, i0: int, n: int) -> dict:
    """Copia de velas 1m con n minutos de precio congelado desde i0 (RV = 0 en esos bloques)."""
    b = {k: np.asarray(v).copy() for k, v in bars.items()}
    for k in ("c", "h", "l"):
        b[k][i0:i0 + n] = b["c"][i0 - 1]
    return b


def test_fit_excluye_bloques_rv0_y_smear_sano():
    bars = vm.synthetic_bars(60 * 24 * 300, 5)
    sucio = bars
    for i0 in range(20_000, 400_000, 40_000):           # tramos planos de 20 min (4 bloques RV=0) como mantenimiento
        sucio = _con_tramo_plano(sucio, i0, 20)
    for h in (3, 12):
        ds = rc.dataset(rc.blocks(sucio), h)
        assert (~rc.limpio(ds["X"], ds["y"])).sum() > 0
        m = rc.fit(ds)
        m_ref = rc.fit(rc.dataset(rc.blocks(bars), h))
        assert m["smear"] < 3 and abs(m["smear"] - m_ref["smear"]) < 0.5       # sin la exclusión el smear se dispara
        assert np.allclose(m["coef"][1:], m_ref["coef"][1:], atol=0.1)


def test_sigma_now_guarda_tramo_plano():
    m = rc.fit(rc.dataset(_blk(), 3))
    bars = vm.synthetic_bars(60 * 24 * 10, 9)
    blk = rc.blocks(bars)
    s = rc.sigma_now(blk, m)
    assert s is not None and 0 < s < 0.05
    plano = rc.blocks(_con_tramo_plano(bars, len(bars["c"]) - 15, 15))     # últimos 15 min congelados
    assert rc.sigma_now(plano, m) is None
    flag = {"datos_reales": True, "simbolos": {"BTCUSDT": {"15m": {"usar": True, "modelo": m}}}}
    b2 = _con_tramo_plano(bars, len(bars["c"]) - 21, 21)        # forecast descarta la vela en curso
    px = float(b2["c"][-1])
    assert rc.forecast(b2, flag, "BTCUSDT", px, {"x": px * 1.01}) is None          # no se muestra toque con sigma absurda
    assert rc.forecast(bars, flag, "BTCUSDT", float(bars["c"][-1]), {"x": px * 1.01}) is not None


def test_validado_sin_smear_absurdo():
    import json
    from pathlib import Path
    m = json.loads((Path(rc.__file__).parent / "validated" / "rangecast.json").read_text())
    for s, d in m["simbolos"].items():
        for name, v in d.items():
            assert v["modelo"]["smear"] < 3, (s, name, v["modelo"]["smear"])
