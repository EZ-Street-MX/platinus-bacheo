import numpy as np

from btcintel import levels as L
from btcintel.research import levels_bt as B

D0 = 20_000 * L.DAY_MS


def _arr(n=3000, seed=0, p=60_000.0):
    rng = np.random.default_rng(seed)
    c = p + np.cumsum(rng.normal(0, 15, n))
    o = np.r_[c[0], c[:-1]]
    return {"t": (D0 + np.arange(n) * L.MIN_MS).astype(float), "o": o, "h": np.maximum(o, c) + 5, "l": np.minimum(o, c) - 5,
            "c": c, "v": np.full(n, 10.0)}


def test_outcome_rebote_ruptura_sin_resolver():
    n = 50
    h = np.full(n, 100.0); l = np.full(n, 99.0); c = np.full(n, 99.5)
    # resistencia 101 tocada en k=5; luego cae a 98 (rebote con atr=2 => x*atr=1 => <=100)
    h[5] = 101; l[8] = 99.9 - 1.0
    r, _ = B.outcome(h, l, c, 5, 101.0, True, 2.0)
    assert r == 1
    h2 = h.copy(); l2 = np.full(n, 100.5); h2[5] = 101; h2[7] = 102.5
    assert B.outcome(h2, l2, c, 5, 101.0, True, 2.0)[0] == -1
    assert B.outcome(np.full(n, 101.0), np.full(n, 100.9), c, 5, 101.0, True, 2.0)[0] == 0


def test_outcome_soporte_simetrico():
    n = 30
    h = np.full(n, 101.0); l = np.full(n, 100.5); c = np.full(n, 100.7)
    l[3] = 100.0; h[6] = 101.1   # soporte 100 tocado; sube >= 100+1
    assert B.outcome(h, l, c, 3, 100.0, False, 2.0)[0] == 1


def test_first_touch_solo_ventana():
    h = np.array([1, 1, 5, 1.0]); l = np.array([0, 0, 0, 0.0])
    assert B.first_touch(h, l, 0, 2, 5.0, True) is None
    assert B.first_touch(h, l, 0, 4, 5.0, True) == 2


def test_atr15_causal():
    a = _arr()
    tc, at = B.atr15(a)
    b = {k: v[:2000].copy() for k, v in a.items()}
    tc2, at2 = B.atr15(b)
    m = len(at2)
    # las ATR calculadas con menos datos coinciden con las de datos completos (salvo ultima vela parcial)
    assert np.allclose(at[: m - 1], at2[: m - 1], equal_nan=True)
    assert np.all(tc % B.M15 == 0)


def test_build_events_sin_lookahead():
    a = _arr(n=3 * 1440 + 600, seed=1)
    T0 = int(a["t"][0]) + 2 * L.DAY_MS
    ev1 = B.build_events(a, 60, t_from=T0, t_to=T0 + 6 * 3600_000)
    assert ev1
    # cambiar el futuro tras el último toque posible no altera los niveles/eventos de las fotos pasadas hasta T_to+60 min+24 h
    b = {k: v.copy() for k, v in a.items()}
    cut = int((T0 + 6 * 3600_000 - a["t"][0]) / L.MIN_MS) + 60 + B.H_MIN + 70
    if cut < len(b["t"]):
        for k in ("o", "h", "l", "c"):
            b[k][cut:] *= 1.3
    ev2 = B.build_events(b, 60, t_from=T0, t_to=T0 + 6 * 3600_000)
    assert [(e["T"], e["kind"], e["res"]) for e in ev1] == [(e["T"], e["kind"], e["res"]) for e in ev2]


def test_paired_diff_detecta_efecto_y_nulo():
    rng = np.random.default_rng(3)
    ev = [{"day": i // 5, "res": 1 if rng.random() < 0.7 else -1, "cres": 1 if rng.random() < 0.5 else -1,
           "pause": 0.1, "cpause": 0.1} for i in range(3000)]
    r = B.paired_diff(ev, 300)
    assert r["diff"] > 0.1 and r["ic95"][0] > 0 and r["p"] < 0.01
    ev0 = [{"day": i // 5, "res": 1 if rng.random() < 0.5 else -1, "cres": 1 if rng.random() < 0.5 else -1,
            "pause": 0.1, "cpause": 0.1} for i in range(3000)]
    r0 = B.paired_diff(ev0, 300)
    assert r0["ic95"][0] < 0 < r0["ic95"][1]
