import importlib.util
from pathlib import Path

import numpy as np

from btcintel.research import harness, micro_bt as mb

ROOT = Path(__file__).resolve().parents[1]


def _desc():
    spec = importlib.util.spec_from_file_location("descargar_micro", ROOT / "scripts" / "descargar_micro.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _arrays(days=3, seed=1):
    bars = harness.synthetic_1m(days=days, seed=seed)
    m = harness.Market(bars)
    a = {k: np.asarray(v, dtype=float) for k, v in m.a1.items()}
    a["t"] = a["t"].astype(np.int64)
    return m, a


def test_simular_coincide_con_harness_sim():
    m, a = _arrays()
    idx = np.arange(100, 3000, 37)
    sp = np.full(len(idx), 0.004)
    s = mb.simular(a, idx, 60, sp)
    for j, i in enumerate(s["idx"]):
        t_dec = int(a["t"][i + 1])               # decisión al cierre de i = apertura de i+1
        for d, nm in ((1, "L"), (-1, "S")):
            r = harness.sim(m, t_dec, d, 0.004, 0.004, horizon_h=1)
            assert abs(r["net_r"] - s[f"R{nm}"][j]) < 1e-9


def test_rasgos_causales():
    _, a = _arrays(days=3)
    n = len(a["t"])
    for k in ("eth_c", "spot_c", "index_c", "premium_c"):
        a[k] = a["c"] * (1 + 0.001 * np.sin(np.arange(n)))
    a["eth_v"], a["eth_bv"], a["spot_v"], a["spot_bv"] = a["v"], a["bv"], a["v"], a["bv"]
    for k in ("n_m1", "n_m2", "n_m5", "n_p1", "n_p2", "n_p5"):
        a[f"bookdepth_{k}"] = np.random.default_rng(0).uniform(1, 2, n)
    for k in ("bS", "sS", "bM", "sM", "bL", "sL"):
        a[f"aggsize_{k}"] = np.random.default_rng(1).uniform(0, 5, n)
    G1 = mb.rasgos(a)
    i = 2500
    b = {k: v.copy() for k, v in a.items()}
    for k, v in b.items():
        if k != "t":
            v[i + 1:] *= 1.37
    G2 = mb.rasgos(b)
    for g in G1:
        x1, x2 = G1[g][1][: i + 1], G2[g][1][: i + 1]
        assert np.allclose(np.nan_to_num(x1, nan=-9), np.nan_to_num(x2, nan=-9)), g


def test_suma_win_nan():
    x = np.array([1.0, 2, np.nan, 4, 5, 6])
    s = mb.suma_win(x, 2)
    assert np.isnan(s[0]) and s[1] == 3 and np.isnan(s[2]) and np.isnan(s[3]) and s[4] == 9 and s[5] == 11


def test_parsers():
    d = _desc()
    d0 = d.dia_ms(__import__("datetime").date(2026, 1, 1))
    csv_bd = "timestamp,percentage,depth,notional\n" + "".join(
        f"2026-01-01 00:00:{s:02d},{p},1,{100 + p}\n" for s in (2, 32) for p in (-5, -4, -3, -2, -1, 1, 2, 3, 4, 5))
    r = d.parse_bookdepth(csv_bd.encode(), d0)
    assert r["n_m1"][0] == 99 and r["n_p5"][0] == 105 and r["n_m1"][1] == 99 and np.isnan(r["n_m1"][2])
    ag = ("id,price,qty,f,l,time,m\n1,100,50,1,1,%d,false\n2,100,60,2,2,%d,false\n3,100,5,3,3,%d,true\n4,100,2000,4,4,%d,true\n"
          % (d0 + 10, d0 + 10, d0 + 70_000, d0 + 70_001)).encode()
    r = d.parse_aggsize(ag, d0)
    assert r["bM"][0] == 11000 and r["sS"][1] == 500 and r["sL"][1] == 200000 and r["nL"][1] == 1


def test_pasa_criterio():
    ok = {"n": 100, "exp_r_neta": 0.1, "p_boot": 0.001, "p_azar": 0.001, "prec_ic95": [0.51, 0.6], "bss": 0.001}
    assert mb.pasa(ok, 0.0028)
    assert not mb.pasa({**ok, "exp_r_neta": -0.1}, 0.0028)
    assert not mb.pasa({**ok, "prec_ic95": [0.49, 0.6]}, 0.0028)
