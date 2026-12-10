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


# ----------------------------------------------------------------------------- --from-db (base SINTÉTICA generada aquí)
import json
import math
import sqlite3
import zlib

from btcintel import signals
from btcintel.bars import bars_to_arrays
from btcintel.features import compute
from btcintel.storage import Store


def make_synthetic_db(path, minutes: int, source: str = "binance", seed: int = 4) -> None:
    """BASE SINTÉTICA (paseo aleatorio, sin valor de mercado): trades 3/min, libro/OI/funding/liquidaciones aleatorios.
    Determinista y de prefijo estable: generar más minutos con la misma semilla solo AÑADE filas al final."""
    rng = np.random.default_rng(seed)
    st = Store(path, source)
    t0, px = 1_700_000_000_000, 100_000.0
    z = lambda x: zlib.compress(json.dumps(x).encode())  # noqa: E731
    for m in range(minutes):
        t = t0 + m * 60_000
        for k in range(3):
            px *= math.exp(rng.normal(0, 0.0005))
            st.add("trades", (t + 5_000 + k * 15_000, px, float(abs(rng.normal(1, 0.3)) + 0.1), int(rng.random() < 0.5), "fut"))
        bids = [[px - 0.1 * (j + 1), float(rng.uniform(1, 5) * (3 if rng.random() < 0.5 else 1))] for j in range(30)]
        asks = [[px + 0.1 * (j + 1), float(rng.uniform(1, 5))] for j in range(30)]
        st.buf["book_snap"].append((t + 30_000, "futures", px, z(bids), z(asks)))
        if rng.random() < 0.05:
            st.add("liquidations", (t + 20_000, "SELL" if rng.random() < 0.5 else "BUY", px, 40.0, px * 40.0, "binance"))
        if m % 1 == 0:
            st.add("oi", (t + 10_000, 80_000.0 + float(rng.normal(0, 200)) + m))
        if m % 60 == 0:
            st.add("funding", (t, px, px, float(rng.normal(0.0001, 0.0003)), t + 8 * 3_600_000))
    st.flush()
    st.db.close()


def test_from_db_synthetic_pipeline(tmp_path):
    p = tmp_path / "sint.sqlite"
    make_synthetic_db(p, 3000)                                   # ~2 días SINTÉTICOS
    rep = learn.learn_from_db(p, ["5m"], COST, n_folds=4, min_days=1.0)
    r = rep["horizontes"]["5m"]
    assert rep["datos_reales"] is True and r["usar"] is False    # paseo aleatorio: no debe validarse
    assert "desequilibrio_libro|anticipa" in r["columnas"] and "funding_extremo|contexto" in r["columnas"]
    assert r["modelo"]["columnas"] == r["columnas"] and len(r["modelo"]["pesos"]) == len(r["columnas"])
    # sin datos suficientes: mensaje claro
    short = learn.learn_from_db(p, ["5m"], COST, min_days=10.0)["horizontes"]["5m"]
    assert short["usar"] is False and "graba" in short["motivo"] and "días más" in short["motivo"]


def test_from_db_rejects_sim_source(tmp_path):
    p = tmp_path / "sim.sqlite"
    make_synthetic_db(p, 300, source="sim")
    rep = learn.learn_from_db(p, ["5m"], COST, min_days=0.0)
    assert rep["datos_reales"] is False and "error" in rep and not rep["horizontes"]


def test_from_db_causality(tmp_path):
    a, b = tmp_path / "a.sqlite", tmp_path / "b.sqlite"
    make_synthetic_db(a, 1500)
    make_synthetic_db(b, 2200)                                    # mismos primeros 1500 min + futuro
    out = []
    for p in (a, b):
        con = sqlite3.connect(p)
        out.append(learn.build_db_dataset(con, "5m", 5))
        con.close()
    k = len(out[0]["bars"]) - 1
    assert k > 1000 and len(out[1]["bars"]) > len(out[0]["bars"])
    assert np.allclose(out[0]["X"][:k], out[1]["X"][:k]) and np.allclose(out[0]["base"][:k], out[1]["base"][:k])
    assert np.abs(out[0]["X"][:k, len(learn.COLUMNS):]).sum() > 0    # la microestructura sí aporta filas no nulas


def test_live_gating_identical_unless_validated():
    f = compute(bars_to_arrays(learn.synthetic_planted(600, seed=5, planted=True)))
    d = learn.build_dataset(learn.synthetic_planted(3000, seed=5, planted=True), H)
    idx = np.arange(d["lo"], d["hi"])
    mdl = learn.fit_model(d["X"][idx], d["y"][idx], 10.0)
    mdl["umbral"] = 0.02
    ev = [Evidence("flujo_agresivo", 1, 0.8, "anticipa", "x", 1.5)]
    ref = signals.build_signal("5m", f, ev, None, {})
    assert ref["modelo"] == "reglas"
    for w in (None, {}, {"datos_reales": True, "horizontes": {"5m": {"usar": False, "modelo": mdl}}},
              {"datos_reales": True, "horizontes": {"5m": {"usar": "true", "modelo": mdl}}},
              {"datos_reales": False, "horizontes": {"5m": {"usar": True, "modelo": mdl}}},
              {"horizontes": {"5m": {"usar": True, "modelo": mdl}}},
              {"datos_reales": True, "horizontes": {"15m": {"usar": True, "modelo": mdl}}}):
        assert signals.build_signal("5m", f, ev, None, {}, w, "real") == ref
    ok = {"datos_reales": True, "horizontes": {"5m": {"usar": True, "modelo": mdl}}}
    assert signals.build_signal("5m", f, ev, None, {}, ok, "sim") == ref        # fuente sim: nunca
    s = signals.build_signal("5m", f, ev, None, {}, ok, "real")
    assert s["modelo"] == "aprendido" and s["calibrated"] is None
    assert abs(s["score"]) <= 1 and s["score"] == round(learn.score_learned(compute_evs(f) + ev, mdl), 3)


def compute_evs(f):
    from btcintel.features import bar_evidence
    return bar_evidence(f, len(f) - 1)
