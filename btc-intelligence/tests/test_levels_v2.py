import numpy as np

from btcintel.research import levels_v2 as V


def test_effect_detecta_diferencia_y_bonferroni():
    rng = np.random.default_rng(0)
    n = 4000
    T = (np.arange(n) // 10) * V.DAY
    ev = {"T": T.astype(float), "r_iman": (rng.random(n) < 0.40).astype(float), "c_iman": (rng.random(n) < 0.30).astype(float)}
    r = V.effect(ev, np.ones(n, bool), "iman", n_boot=300)
    assert 1.2 < r["ratio"] < 1.5 and r["p"] < V.ALPHA and r["ic95_ratio"][0] > 1
    ev["c_iman"] = (rng.random(n) < 0.40).astype(float)
    assert V.effect(ev, np.ones(n, bool), "iman", n_boot=300)["p"] > V.ALPHA
    assert abs(V.ALPHA - 0.05 / 40) < 1e-12


def test_metrics_toque_y_continuacion():
    n = 600
    t = np.arange(n) * 60_000.0
    c = np.r_[np.full(300, 100.0), np.linspace(100, 110, 300)]
    a = {"t": t, "o": c, "h": c + 0.05, "l": c - 0.05, "c": c, "v": np.ones(n)}
    a["c"][:300] += np.sin(np.arange(300)) * 0.01                      # sigma > 0
    idx5 = np.flatnonzero((t.astype(np.int64) + 60_000) % 300_000 == 0)
    s = V.Snap(a, 300, int(t[300]), idx5)
    touch, pausa, cont, reac = V.metrics(a, s, 101.0, True, idx5)
    assert touch == 1.0 and pausa > 0 and reac > 0 and cont == 1.0        # rompe y sigue subiendo
    assert V.metrics(a, s, 90.0, False, idx5)[0] == 0.0                   # nivel por debajo: nunca se toca
