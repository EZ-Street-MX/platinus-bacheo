import numpy as np

from btcintel.research import eventos_bt as e


def _k(n=3000, seed=1):
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 1e-3, n)))
    o = np.r_[100.0, c[:-1]]
    t = 1_606_780_800_000 + np.arange(n, dtype=np.int64) * 60_000
    return {"t": t, "o": o, "h": np.maximum(o, c) * 1.0002, "l": np.minimum(o, c) * 0.9998, "c": c, "v": np.ones(n), "bv": np.ones(n) / 2}


def test_sin_solape():
    m = e.sin_solape(np.array([10, 12, 30, 40, 46]), 15)
    assert m.tolist() == [True, False, True, False, True]


def test_extremo_usa_sigma_previa_y_signo():
    k = _k()
    k["c"][2000:] *= 1.05                      # salto en el cierre del minuto 2000
    sig = np.full(len(k["c"]), 1e-3)
    i, d = e.ev_extremo(k, sig, 5.0, 5)
    assert 2000 in i and d[list(i).index(2000)] == 1
    assert (i >= 5).all()


def test_cierre_4h_alineado():
    k = _k(1440)
    i, d = e.ev_cierre(k, 240)
    assert ((k["t"][i] + 60_000) % (240 * 60_000) == 0).all() and len(i) == 6
    assert set(np.unique(d)) <= {-1, 1}


def test_boot_p_detecta_media_positiva():
    rng = np.random.default_rng(0)
    g = np.repeat(np.arange(100), 10)
    _, p_pos, _ = e.boot_p(rng.normal(0.5, 1, 1000), g, B=500)
    _, p_nul, _ = e.boot_p(rng.normal(-0.2, 1, 1000), g, B=500)
    assert p_pos < 0.01 and p_nul > 0.5
