"""Aprendizaje de pesos: recupera ventaja plantada, no inventa ventaja en paseo aleatorio, purga/embargo y causalidad."""
import numpy as np
from btcintel import learn
from btcintel.features import Evidence

COST = 2 * 5 / 1e4
H = 5


def test_logistic_recovers_coefficients():
    rng = np.random.default_rng(0)
    Z = rng.normal(size=(5000, 3))
    y = (rng.random(5000) < learn._sigmoid(1.2 * Z[:, 0] - 0.7 * Z[:, 1] + 0.3)).astype(float)
    w, b = learn.fit_logistic(Z, y, 1.0)
    assert abs(w[0] - 1.2) < 0.15 and abs(w[1] + 0.7) < 0.15 and abs(w[2]) < 0.15 and abs(b - 0.3) < 0.15


def test_purge_and_embargo():
    n, lo_t, hi_t, emb = 1000, 500, 600, 7
    for solo_pasado in (True, False):
        tr = learn.purged_train_indices(n, lo_t, hi_t, H, emb, 0, solo_pasado)
        assert not np.any((tr >= lo_t - H) & (tr < hi_t + emb))
    assert learn.purged_train_indices(n, lo_t, hi_t, H, emb, 0, True).max() == lo_t - H - 1
    assert learn.purged_train_indices(n, lo_t, hi_t, H, emb, 0, False).min() == 0
    assert learn.purged_train_indices(n, lo_t, hi_t, H, emb, 0, False).max() == n - 1


def test_no_future_information():
    bars = learn.synthetic_planted(1500, seed=3, planted=True)
    d1 = learn.build_dataset(bars, H)
    k = 900
    d2 = learn.build_dataset(bars[:k], H)
    assert np.allclose(d1["X"][:k], d2["X"])                 # la fila i no cambia al quitar el futuro
    assert np.allclose(d1["base"][:k], d2["base"])
    alt = bars[:k] + learn.synthetic_planted(600, seed=99)    # futuro distinto
    d3 = learn.build_dataset(alt, H)
    assert np.allclose(d1["X"][:k], d3["X"][:k])
    # etiqueta: apertura i+1 -> cierre i+h
    i = 700
    assert abs(d1["ret"][i] - (bars[i + H].c / bars[i + 1].o - 1)) < 1e-12


def test_planted_edge_is_learned():
    bars = learn.synthetic_planted(6000, seed=12, planted=True)
    d = learn.build_dataset(bars, H)
    wf = learn.walk_forward(d, COST)
    assert wf["modelo"]["logloss"] < wf["base"]["logloss"]
    assert wf["modelo"]["logloss"] < np.log(2)
    r = learn.learn_horizon(bars, H, COST)
    w = np.abs(np.array(r["modelo"]["pesos"]))
    top = learn.COLUMNS[int(np.argmax(w))]
    assert top.startswith("flujo_agresivo")
    assert 0.0 < r["modelo"]["lambda"] <= learn.LAMBDAS[-1]


def test_random_walk_not_used():
    for seed in (11, 21):
        r = learn.learn_horizon(learn.synthetic_planted(6000, seed=seed), H, COST)
        assert r["usar"] is False and r["motivo"]


def test_score_learned_range():
    bars = learn.synthetic_planted(3000, seed=5, planted=True)
    d = learn.build_dataset(bars, H)
    idx = np.arange(d["lo"], d["hi"])
    m = learn.fit_model(d["X"][idx], d["y"][idx], 10.0)
    ev = Evidence("flujo_agresivo", 1, 1.0, "confirma", "x", 1.5)
    s = learn.score_learned([ev], m)
    assert -1 <= s <= 1 and learn.score_learned([], m) == learn.score_learned([], m)
