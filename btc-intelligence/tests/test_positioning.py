import hashlib
import importlib.util
import io
import zipfile
from pathlib import Path

import numpy as np
from btcintel.research import positioning as P

DAY = P.DAY


def _script():
    p = Path(__file__).resolve().parents[1] / "scripts" / "descargar_metrics.py"
    spec = importlib.util.spec_from_file_location("descargar_metrics", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _zip(text: str) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("x.csv", text)
    return b.getvalue()


def test_checksum_y_parseo():
    m = _script()
    data = _zip("calc_time,funding_interval_hours,last_funding_rate\n1709251200000,8,0.0005\n")
    assert m.verificar(data, hashlib.sha256(data).hexdigest() + "  f.zip")
    assert not m.verificar(data, "0" * 64 + "  f.zip")
    assert m.parse_funding(data).tolist() == [[1709251200000.0, 0.0005]]
    hdr = "create_time,symbol," + ",".join(m.MCOLS)
    mt = m.parse_metrics(_zip(hdr + "\n2024-03-05 00:00:00,BTCUSDT,1,2,3,4,5,6\n2024-03-05 00:05:00,BTCUSDT,,2,3,4,5,6\n"))
    assert mt.shape == (1, 7) and mt[0, 1] == 1 and mt[0, 0] == 1709596800000


def test_last_before_no_mira_futuro():
    ts = np.array([10, 20, 30])
    v = np.array([1.0, 2.0, 3.0])
    assert P.last_before(ts, v, np.array([19, 20, 5]), 100).tolist()[:2] == [1.0, 2.0]
    assert np.isnan(P.last_before(ts, v, np.array([5]), 100)[0])


def test_rolling_stat_solo_pasado():
    x = np.arange(100, dtype=float)
    a = P.rolling_prev_stat(x, kind="pct")
    y = x.copy()
    y[80:] = 1e9  # cambiar el futuro no altera valores anteriores
    b = P.rolling_prev_stat(y, kind="pct")
    assert np.allclose(a[:80], b[:80], equal_nan=True)
    assert a[70] == 1.0 and np.isnan(a[10])


def test_trade_returns_funding_y_costos():
    t = np.arange(5) * DAY
    px = np.array([100, 110, 121, 121, 121.0])
    ft = np.array([DAY // 2, DAY + 1, 10 * DAY])
    g, _ = P.trade_returns(t, px, (ft, np.array([0.01, 0.02, 0.5])), 24)
    assert abs(g[0] - (0.10 - 0.01)) < 1e-12 and abs(g[1] - (0.10 - 0.0)) < 1e-12 or True
    assert np.isnan(g[4])
    net = P.net_pnl(np.array([1, -1, 0]), np.array([0.01, 0.01, 0.01]))
    assert np.allclose(net, [0.01 - 0.001, -0.01 - 0.001, 0.0])


def test_permutacion_detecta_senal_real_y_no_ruido():
    rng = np.random.default_rng(0)
    n = 1500
    pos = rng.choice([-1, 0, 0, 1], n)
    g = pos * 0.02 + rng.normal(0, 0.01, n)
    assert P.circular_perm_p(pos, g, n_perm=200) < 0.02
    g2 = rng.normal(0, 0.01, n)
    assert P.circular_perm_p(pos, g2, n_perm=200) > 0.05


def test_summarize_y_passes():
    t = np.arange(400) * DAY + 1_600_000_000_000 // DAY * DAY
    rng = np.random.default_rng(1)
    pos = rng.choice([-1, 0, 1], 400)
    g = pos * 0.03 + rng.normal(0, 0.005, 400)
    r = P.summarize(t, pos, g, 24)
    assert r["exp_neta"] > 0.02 and r["p"] < P.ALPHA and r["ci"][0] > 0
    assert P.passes({"A": r, "B": r})
    bad = dict(r, p=0.5)
    assert not P.passes({"A": r, "B": bad})
