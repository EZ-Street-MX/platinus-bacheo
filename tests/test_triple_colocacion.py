"""Pruebas sintéticas de triple colocación y fusión (datos simulados, no mediciones)."""

import numpy as np

from scripts.triple_colocacion import bootstrap_por_via, fusionar, hampel, sesgo_robusto, sigma_m2, triple


def _sim(n=4000, sig=(1.0, 2.0, 4.0), seed=0, esc=(1.0, 1.0, 1.0)):
    r = np.random.default_rng(seed)
    z = r.normal(20, 6, n)
    return np.column_stack([e * z + r.normal(0, s, n) for e, s in zip(esc, sig, strict=True)])


def test_recupera_sigmas_conocidas():
    t = triple(_sim())
    for v, s in zip(t["var_estandar"], (1, 2, 4), strict=True):
        assert abs(np.sqrt(v) - s) < 0.25 * s
    for v, s in zip(t["var_escala"], (1, 2, 4), strict=True):
        assert abs(np.sqrt(v) - s) < 0.25 * s


def test_escala_distinta_solo_con_version_escalada():
    t = triple(_sim(esc=(1.0, 0.8, 1.0), sig=(1.0, 1.0, 1.0), n=8000))
    assert abs(t["beta"][1] - 0.8) < 0.05
    assert abs(np.sqrt(t["var_escala"][0]) - 1.0) < 0.2


def test_bootstrap_ic_cubre_verdad():
    X = _sim(n=3000)
    vias = np.repeat(np.arange(30), 100)
    b = bootstrap_por_via(X, vias, n=200)
    for i, s in enumerate((1, 2, 4)):
        assert b["sig_estandar"][0][i] <= s <= b["sig_estandar"][2][i]


def test_fusion_reduce_sigma_y_pesa_mejor_fuente():
    w = np.array([[10.0, 14.0, np.nan]])
    f, s = fusionar(w, np.array([1.0, 2.0, 4.0]))
    assert abs(f[0] - 10.8) < 1e-9 and abs(s[0] - 1 / np.sqrt(1.25)) < 1e-9


def test_sesgo_robusto_solo_si_ic_excluye_1():
    assert sesgo_robusto((0.7, 0.9), (-1, 1))
    assert not sesgo_robusto((0.8, 1.2), (-1, 1))
    assert not sesgo_robusto((0.2, 1.5), (-1, 1))


def test_hampel_y_sigma_m2():
    y = np.full(11, 20.0)
    y[5] = 40
    assert hampel(y, np.full(11, 1.0))[5] == 20
    L, s = np.full(4, 50.0), np.full(4, 2.0)
    pos = np.arange(4) * 50.0
    assert sigma_m2(L, s, "independiente") == 200 and sigma_m2(L, s, "correlado") == 400
    assert 200 < sigma_m2(L, s, "exp", 100, pos) < 400
