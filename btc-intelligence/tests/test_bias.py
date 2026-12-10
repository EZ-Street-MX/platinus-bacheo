import numpy as np

from btcintel.bias import (H_MS, M15_MS, DirectionBias, bias_stats, evaluate_changes, run_path, score_series)

T0 = 1_760_000_400_000 - 1_760_000_400_000 % (24 * H_MS)


def bars_1h(logp: np.ndarray, seed: int = 1, flow: float = 0.0) -> dict:
    rng = np.random.default_rng(seed)
    c = 60_000 * np.exp(logp)
    o = np.concatenate(([c[0]], c[:-1]))
    w = np.abs(rng.normal(0, 0.0015, (2, len(c))))
    v = rng.uniform(500, 1500, len(c))
    r = np.diff(logp, prepend=logp[0])
    bv = v * np.clip(0.5 + flow * np.sign(r) + rng.normal(0, 0.02, len(c)), 0.05, 0.95)
    return {"t": T0 + np.arange(len(c)) * H_MS, "o": o, "h": np.maximum(o, c) * (1 + w[0]),
            "l": np.minimum(o, c) * (1 - w[1]), "c": c, "v": v, "bv": bv}


def path(a):
    s = score_series(a)
    n = len(a["c"])
    step_t = T0 + H_MS + np.arange(4 * n) * M15_MS
    idx = np.minimum(np.arange(4 * n) // 4, n - 1)
    return run_path(s, a["t"], step_t, a["c"][idx]), step_t


def test_strong_trend_long_and_stable():
    rng = np.random.default_rng(3)
    n = 60 * 24
    r = rng.normal(0, 0.003, n)
    r[20 * 24:] += 0.0015                          # +3.6 %/día desde el día 20
    (dirs, ch), step_t = path(bars_1h(np.cumsum(r), flow=0.05))
    tail = dirs[-20 * 96:]                         # últimos 20 días
    assert (tail == 1).all()
    assert sum(1 for c in ch if c["t"] >= step_t[-20 * 96]) == 0


def test_noise_few_changes_mostly_neutral():
    rng = np.random.default_rng(7)
    n = 50 * 24                                    # 20 días de calentamiento + 30 evaluados
    logp = 0.004 * rng.normal(0, 1, n)             # ruido alrededor de un nivel fijo
    (dirs, ch), step_t = path(bars_1h(logp, seed=7))
    start = step_t[20 * 24 * 4]
    n_chg = sum(1 for c in ch if c["t"] >= start)
    assert n_chg <= 30                             # <= 1 por día en 30 días
    assert np.mean(dirs[20 * 96:] == 0) > 0.5


def test_reversal_changes_after_invalidation():
    rng = np.random.default_rng(5)
    n = 50 * 24
    r = rng.normal(0, 0.002, n)
    r[: 35 * 24] += 0.0012
    r[35 * 24:] -= 0.004                           # caída fuerte desde el día 35
    a = bars_1h(np.cumsum(r), seed=5)
    (dirs, ch), step_t = path(a)
    peak = T0 + 35 * 24 * H_MS
    assert dirs[35 * 96 - 1] == 1
    after = [c for c in ch if c["t"] >= peak]
    assert after and after[0]["event"] == "invalidacion" and after[0]["dir"] in (0, -1)
    assert dirs[-1] == -1


def test_score_is_causal():
    rng = np.random.default_rng(9)
    a = bars_1h(np.cumsum(rng.normal(0.0002, 0.003, 40 * 24)), seed=9)
    full = score_series(a)
    k = 30 * 24 + 7
    part = score_series({x: v[:k] for x, v in a.items()})
    for key in ("score", "momentum", "tendencia", "estructura", "flujo", "atr4", "swing_lo4", "swing_hi4"):
        np.testing.assert_allclose(part[key], full[key][:k], equal_nan=True, err_msg=key)


def test_update_ignores_future_and_throttles():
    rng = np.random.default_rng(2)
    a = bars_1h(np.cumsum(rng.normal(0.001, 0.003, 40 * 24)), seed=2)
    now = int(a["t"][30 * 24])                     # velas con t >= now aún no han cerrado
    cut = {x: v[: 30 * 24] for x, v in a.items()}
    b1, b2 = DirectionBias(), DirectionBias()
    o1 = b1.update(now + 60_000, {"1h": a})
    o2 = b2.update(now + 60_000, {"1h": cut})
    assert o1["dir"] == o2["dir"] and o1["score"] == o2["score"] and o1["invalidation"] == o2["invalidation"]
    assert o1["dir"] in ("LONG", "SHORT", "SIN VENTAJA") and len(o1["reasons"]) <= 3
    assert b1.update(now + 5 * 60_000, {"1h": a}) is o1          # misma vela de 15 m => sin recálculo
    assert set(o1) >= {"dir", "score", "since_ms", "start_price", "invalidation", "reasons", "changes_7d"}


def test_evaluate_one_percent():
    t = np.arange(10) * 60_000
    c = np.full(10, 100.0)
    h, l = c + 0.1, c - 0.1
    h[3] = 101.2                                   # +1.2 % en la vela 3
    l[6] = 98.5                                    # −1.5 % en la vela 6
    bars = {"t": t, "h": h, "l": l, "c": c}
    hz = {"5m": 5 * 60_000, "10m": 10 * 60_000}
    ev = evaluate_changes([{"t": 0, "dir": 1, "price": 100.0}, {"t": 0, "dir": -1, "price": 100.0},
                           {"t": 0, "dir": 0, "price": 100.0}], bars, hz)
    assert len(ev) == 2
    lg, sh = ev
    assert lg["5m"]["acierto"] is True and lg["10m"]["acierto"] is True
    assert sh["5m"]["acierto"] is False and sh["10m"]["acierto"] is False
    assert abs(lg["5m"]["mfe"] - 0.012) < 1e-9 and abs(lg["10m"]["mae"] + 0.015) < 1e-9
    assert lg["10m"]["ret"] == 0.0 and lg["10m"]["completo"]
    # ambos en la misma vela => ambiguo; sin datos suficientes => ret None
    h2 = h.copy(); l2 = l.copy(); l2[3] = 98.9
    e2 = evaluate_changes([{"t": 0, "dir": 1, "price": 100.0}], {"t": t, "h": h2, "l": l2, "c": c}, {"1h": 3_600_000})
    assert e2[0]["1h"]["acierto"] == "ambiguo" and e2[0]["1h"]["ret"] is None
    st = bias_stats(ev, ("5m",))
    assert st["5m"]["todos"]["aciertos"] == 1 and st["5m"]["todos"]["fallos"] == 1


def test_projection_shapes_and_limits():
    from btcintel.bias import projection
    rng = np.random.default_rng(4)
    a = bars_1h(np.cumsum(rng.normal(0.001, 0.003, 60 * 24)), seed=4)
    now = int(a["t"][-1] + H_MS)
    b = DirectionBias()
    st = b.update(now, {"1h": a})
    pr = projection(st, {"1h": a}, None, now)
    assert pr["disponible"] and not pr["validado"] and pr["dir"] == st["dir"]
    assert len(pr["linea_central"]) == 25 and len(pr["bandas"]["80"]["lo"]) == 24
    assert set(pr["cono"]) == {"4h", "24h"}
    c = pr["cono"]["24h"]
    assert c["p2_5"] <= c["p10"] <= c["p50"] <= c["p90"] <= c["p97_5"]
    if pr["dir_code"]:
        assert 1.0 <= pr["target"]["dist_pct"] <= 5.0
    pn = projection({"dir": "SIN VENTAJA"}, {"1h": a}, None, now)
    assert pn["target"] is None and pn["linea_central"][-1][1] == pn["price"]
    pl = projection({"dir": "LONG", "invalidation": 1.0}, {"1h": a}, None, now)
    assert 1.0 <= pl["target"]["dist_pct"] <= 5.0 and pl["target"]["lo"] < pl["target"]["price"] < pl["target"]["hi"]
