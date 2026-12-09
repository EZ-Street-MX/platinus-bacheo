import numpy as np
from btcintel.research import trend as T


def _px(n=400, seed=1):
    r = np.random.default_rng(seed).normal(0.0005, 0.03, n)
    return 100 * np.cumprod(1 + r)


def test_no_lookahead():
    c = _px()
    p1 = T.positions(c, (20,), True)
    c2 = c.copy()
    c2[300:] *= 3  # cambiar el futuro no altera posiciones pasadas
    p2 = T.positions(c2, (20,), True)
    assert np.array_equal(p1[:300], p2[:300], equal_nan=True)


def test_position_earns_next_day_only():
    c = np.array([100, 110, 121.0, 100])
    pos = np.array([1.0, 1.0, 0.0, 0.0])
    x = T.pnl(c, pos, cost_side=0, funding=0)
    assert np.allclose(x["gross"], [0.1, 0.1, 0.0])  # pos[t] * ret[t+1]


def test_costs_applied():
    c = _px(50)
    pos = np.ones(50)
    a = T.pnl(c, pos, cost_side=0, funding=0)["net"]
    b = T.pnl(c, pos)["net"]
    assert np.isclose(a[0] - b[0], T.COST_SIDE + T.FUNDING_DAY)   # entrada
    assert np.isclose(a[5] - b[5], T.FUNDING_DAY)                 # solo funding


def test_cap_and_longflat():
    c = _px(200)
    p = T.positions(c, (20, 60), False)
    assert np.nanmin(p) >= 0 and np.nanmax(p) <= T.CAP + 1e-9


def test_resample_and_null():
    t = np.arange(0, 8 * 60) * 60_000
    ts, cl = T.resample(t, np.arange(len(t), dtype=float), 14_400_000)
    assert len(ts) == 2 and cl[0] == 239
    c = _px(600)
    pos = T.positions(c, (20,), True)
    x = T.pnl(c, pos)
    assert 0 < T.block_null_p(pos, x["ret"], T.sharpe(x["net"][x["valid"]]), n=50) <= 1
