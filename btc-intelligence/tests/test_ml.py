import numpy as np
from btcintel.bars import bars_to_arrays, resample
from btcintel.ml.features import NAMES, build_features, matrix
from btcintel.ml.train import (
    Arm,
    apply_isotonic,
    auc,
    fit_isotonic,
    fit_logistic,
    predict_logistic,
    simulate_policy,
    train_fold,
)
from btcintel.research.harness import synthetic_1m

H = 3_600_000


def _arr(days=20):
    return bars_to_arrays(resample(synthetic_1m(days, seed=5), H))


def test_features_sin_lookahead():
    a = _arr()
    full = matrix(build_features(a))
    k = 300
    cut = {key: v[: k + 1] for key, v in a.items()}
    part = matrix(build_features(cut))
    # la fila k calculada con datos hasta k es idéntica a la calculada con la serie completa
    assert np.allclose(full[: k + 1][:, :21], part[:, :21], equal_nan=True)
    assert np.isfinite(part[k, :21]).all()
    # alterar datos futuros no cambia la fila k
    mod = {key: v.copy() for key, v in a.items()}
    for key in ("c", "h", "l", "v", "bv"):
        mod[key][k + 1:] *= 1.5
    assert np.allclose(matrix(build_features(mod))[k, :21], full[k, :21], equal_nan=True)
    assert len(NAMES) == full.shape[1]


def test_logistica_aprende_y_calibra():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(3000, 3))
    y = (rng.random(3000) < 1 / (1 + np.exp(-2 * X[:, 0]))).astype(float)
    m = fit_logistic(X[:2000], y[:2000], 10.0)
    p = predict_logistic(m, X[2000:])
    assert auc(p, y[2000:]) > 0.7
    iso = fit_isotonic(p, y[2000:])
    pc = apply_isotonic(iso, p)
    assert np.all(np.diff(iso["y"]) >= -1e-12) and 0 <= pc.min() and pc.max() <= 1
    assert abs(auc(rng.random(2000), (rng.random(2000) < .5).astype(float)) - 0.5) < 0.06


def test_purga_sin_solapamiento_de_etiquetas():
    rng = np.random.default_rng(1)
    n = 2000
    t = np.arange(n) * H
    te = t + 48 * H                      # cada etiqueta dura 48 h
    X, y = rng.normal(size=(n, 2)), (rng.random(n) < .4).astype(float)
    arm = Arm("x", t, X, y, rng.normal(size=n), te.astype(float))
    start = int(t[1500])
    md = train_fold(arm, start, 24 * H)
    assert md is not None
    # muestras admisibles: etiqueta terminada antes de start - embargo; el n_train lo refleja (no incluye las ultimas ~72 h)
    assert md["n_train"] == int((te < start - 24 * H).sum())
    assert md["n_train"] <= 1500 - 72


def test_politica_una_posicion():
    ev = [(0, 10, 0.9, 0.5, 1.0), (5, 15, 0.9, 0.5, -1.0), (11, 20, 0.4, 0.5, 5.0), (12, 30, 0.8, 0.5, 2.0)]
    assert simulate_policy(ev) == [(0, 1.0), (12, 2.0)]
