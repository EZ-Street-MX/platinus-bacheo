"""El backtest no debe inventar ventaja (paseo aleatorio) y sí detectarla cuando existe (señal plantada)."""
import math
import random

import numpy as np

from btcintel.backtest.evaluate import scores_for, select, stats, trade, walk_forward, wilson
from btcintel.bars import Bar


def series(n, seed, planted=False):
    r = random.Random(seed)
    px, out, nxt, fr = 100_000.0, [], 0.0, []
    for i in range(n):
        o = px
        px *= math.exp(r.gauss(nxt, 0.001))
        v = abs(r.gauss(50, 10)) + 1
        frac = r.uniform(0.3, 0.7)
        out.append(Bar(i * 60_000, o, max(o, px) * 1.0002, min(o, px) * 0.9998, px, v, v * frac, 10))
        # señal plantada: el flujo agresivo neto de las últimas 10 velas predice el retorno siguiente
        fr = (fr + [frac])[-10:]
        nxt = (sum(fr) / len(fr) - 0.5) * 0.004 if planted else 0.0
    return out


def test_random_walk_has_no_edge():
    sc, m = scores_for(series(6000, 11))
    wf = walk_forward(sc, m, 5, cost=0.0)
    oos = wf["fuera_de_muestra"]
    if oos["n"]:
        assert wf["comparacion"]["p_valor_vs_aleatorio"] > 0.01


def test_planted_edge_is_detected():
    sc, m = scores_for(series(6000, 12, planted=True))
    wf = walk_forward(sc, m, 5, cost=0.0)
    assert wf["fuera_de_muestra"]["n"] > 30
    assert wf["fuera_de_muestra"]["acierto_dir"] > 0.55
    assert wf["comparacion"]["p_valor_vs_aleatorio"] < 0.05


def test_costs_and_non_overlap():
    sc = np.zeros(100); sc[10] = sc[11] = sc[12] = 0.9
    i, d = select(sc, 0.5, 5, 0, 100)
    assert list(i) == [10]                               # no solapadas
    m = {"o": np.full(100, 100.0), "c": np.full(100, 100.0), "sd": np.full(100, 0.001), "t": np.arange(100)}
    t = trade(i, d, m, 5, cost=0.001)
    assert t.net[0] == -0.001                            # sin movimiento, se pierde la comisión
    assert stats(t, m, 5)["n"] == 1


def test_wilson():
    lo, hi = wilson(50, 100)
    assert 0.40 < lo < 0.41 and 0.59 < hi < 0.60
