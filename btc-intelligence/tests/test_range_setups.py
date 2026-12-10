import numpy as np
from btcintel import rangecast as rc
from btcintel import volmodel as vm
from btcintel.research import range_setups as rs

Q_U = np.array([0.5, 1.0, 2.0])
Q_D = np.array([0.5, 1.0, 2.0])


def test_h1_filtra_tp_lejano():
    px, sig = 100.0, 0.01                     # q50 del max = 100*exp(0.01) ~ 101.005
    assert rs.h1_ok(1, px, 100.9, sig, Q_U, Q_D)
    assert not rs.h1_ok(1, px, 101.5, sig, Q_U, Q_D)
    assert rs.h1_ok(-1, px, 99.1, sig, Q_U, Q_D)
    assert not rs.h1_ok(-1, px, 98.5, sig, Q_U, Q_D)


def test_h2_aleja_stop_solo_si_esta_mas_cerca():
    px, sig = 100.0, 0.01                     # cola 10 % = 100*exp(-0.02) ~ 98.02
    assert abs(rs.h2_stop(1, px, 99.5, sig, Q_U, Q_D) - 98.0199) < 1e-3
    assert rs.h2_stop(1, px, 97.0, sig, Q_U, Q_D) == 97.0
    assert abs(rs.h2_stop(-1, px, 100.5, sig, Q_U, Q_D) - 102.0201) < 1e-3
    assert rs.h2_stop(-1, px, 103.0, sig, Q_U, Q_D) == 103.0


def test_rangewf_causal_y_lookup():
    blk = rc.blocks(vm.synthetic_bars(60 * 24 * 900))
    w = rs.RangeWF(blk, 12, start_months=18, refit_days=90)
    assert w.first is not None
    t_ok = int(blk["t"][-10]) + vm.BLOCK_MS
    r = w.lookup(t_ok)
    assert r is not None and r[0] > 0 and np.all(np.diff(r[1]) >= 0)
    assert w.lookup(int(blk["t"][100]) + vm.BLOCK_MS) is None          # antes del primer ajuste: sin modelo
    # cambiar el futuro no altera sigma pasado (sin look-ahead)
    b2 = {k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in blk.items()}
    b2["h"][-300:] *= 1.5
    b2["rv"] = b2["rv"].copy()
    w2 = rs.RangeWF(b2, 12)
    k = len(blk["t"]) - 2000
    assert w.lookup(int(blk["t"][k]) + vm.BLOCK_MS)[0] == w2.lookup(int(blk["t"][k]) + vm.BLOCK_MS)[0]


def test_perm_y_decide():
    ra = np.full(50, 1.0)
    rf = np.full(50, -1.0)
    assert rs.perm_p(ra, rf, 2000) < 0.01
    ok = {"n": 100, "exp_r_neta": 0.2, "p_t": 0.001, "p_perm": 0.001, "anios_pos": "3/4"}
    rep = {"agrupado": {a: ok for a in ("H1", "H2", "H3")},
           "por_simbolo": {"BTC": {a: ok for a in ("H1", "H2", "H3")}}}
    assert all(x["pasa"] for x in rs.decide(rep).values())
    rep["agrupado"]["H2"] = {**ok, "p_perm": 0.3}
    assert not rs.decide(rep)["H2"]["pasa"] and rs.decide(rep)["H1"]["pasa"]
