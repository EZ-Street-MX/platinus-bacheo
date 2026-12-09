import numpy as np
from btcintel.bars import bars_to_arrays
from btcintel.ml import corto
from btcintel.research.harness import synthetic_1m


def _a(days=40, seed=2):
    return bars_to_arrays(synthetic_1m(days, seed=seed))


def test_features_sin_lookahead():
    a = _a()
    full = corto.build_features(a)
    k = 20_000
    part = corto.build_features({key: v[: k + 1] for key, v in a.items()})
    assert np.allclose(full[: k + 1], part, equal_nan=True)


def test_features_cambiar_futuro_no_cambia_pasado():
    a = _a()
    b = {k: v.copy() for k, v in a.items()}
    for k in ("o", "h", "l", "c", "v", "bv"):
        b[k][30_000:] *= 1.7
    fa, fb = corto.build_features(a), corto.build_features(b)
    assert np.allclose(fa[:30_000], fb[:30_000], equal_nan=True)


def test_targets_usan_open_siguiente_y_close_h():
    a = _a(5)
    tg = corto.build_targets(a, 5)
    i = 100
    assert np.isclose(tg["ret"][i], a["c"][i + 5] / a["o"][i + 1] - 1)
    assert np.isnan(tg["ret"][-1]) and np.isnan(tg["range"][-1])
    assert tg["range"][i] >= abs(tg["ret"][i]) - 1e-12


def test_purga_y_embargo():
    t = (1_577_836_800_000 + np.arange(3 * 525_600) * 60_000).astype("int64")   # 2020-2022
    idx = corto.origins(t)
    tr, te = corto.split_purged(t, idx, 2022, 15)
    assert len(tr) and len(te)
    assert tr.max() + 15 + corto.EMBARGO < te.min()          # ninguna etiqueta del train toca el test ni su embargo
    assert (corto.year_of(t[te]) == 2022).all()
    assert (np.diff(idx) == 5).all()


def test_gbm_aprende_senal_y_es_neutro_en_ruido():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(6000, 4))
    y = (X[:, 1] + 0.3 * rng.normal(size=6000) > 0).astype(float)
    m = corto.fit_gbm(X[:4000], y[:4000], rounds=20)
    assert corto.auc(corto.predict_gbm(m, X[4000:]), y[4000:].astype(int)) > 0.85
    yn = (rng.random(6000) > 0.5).astype(float)
    m = corto.fit_gbm(X[:4000], yn[:4000], rounds=20)
    assert abs(corto.auc(corto.predict_gbm(m, X[4000:]), yn[4000:].astype(int)) - 0.5) < 0.06


def test_A_sintetico_sin_ventaja_no_pasa():
    a = _a(1000, seed=6)   # paseo aleatorio: el delta es contemporáneo, no predictivo
    r = corto.run_A(a, 5, "logit", [2025], n_perm=100)
    assert r["years"] and not corto.veredicto_A(r)["pasa"]


def test_B_detecta_agrupamiento_de_volatilidad():
    rng = np.random.default_rng(1)
    n = 800 * 1440
    sig = 5e-4 * np.exp(0.8 * np.sin(np.arange(n) / 4000.0) + 0.3 * np.cumsum(rng.normal(0, 0.01, n)) / 10)
    c = 60_000 * np.exp(np.cumsum(rng.normal(0, 1, n) * sig))
    o = np.r_[c[0], c[:-1]]
    w = 1 + np.abs(rng.normal(0, 3e-4, n))
    t = (1_640_995_200_000 + np.arange(n) * 60_000).astype("int64")   # 2022-01-01
    a = {"t": t, "o": o, "h": np.maximum(o, c) * w, "l": np.minimum(o, c) / w, "c": c, "v": np.full(n, 10.0), "bv": np.full(n, 5.0)}
    r = corto.run_B(a, 15, [2023])
    assert r["years"][2023]["rango"]["r2_vs_b0"] > 0.2
