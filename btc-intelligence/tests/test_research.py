import json

import numpy as np
from btcintel.bars import Bar
from btcintel.research.candidates import all_candidates, value_area
from btcintel.research.cli import main, run
from btcintel.research.harness import (
    H_MS,
    Market,
    metrics,
    permutation_test,
    run_candidate,
    sim,
    synthetic_1m,
)

T0 = 1_700_000_000_000 - 1_700_000_000_000 % 86_400_000


def _flat(n, px=100.0):
    return [Bar(T0 + k * 60_000, px, px, px, px, 1.0, 0.5) for k in range(n)]


def test_sim_stop_tp_time_y_costos():
    b = _flat(300)
    b[10] = Bar(b[10].t, 100, 101.5, 100, 101, 1, .5)               # tp +1 % a 101
    m = Market(b)
    r = sim(m, T0, 1, 0.005, 0.01, 24, cost=0.0)
    assert r["kind"] == "tp" and abs(r["net_r"] - 2.0) < 1e-9
    r = sim(m, T0, 1, 0.005, 0.01, 24, cost=0.001)
    assert abs(r["net_r"] - (0.01 - 0.002) / 0.005) < 1e-9
    r = sim(m, T0, -1, 0.005, 0.01, 24, cost=0.0)                   # short: sube 1.5 % => stop
    assert r["kind"] == "stop" and abs(r["net_r"] + 1) < 1e-9
    assert sim(Market(_flat(300)), T0, 1, 0.005, 0.01, 1, cost=0.0)["kind"] == "time"


def test_stop_y_tp_misma_vela_gana_stop():
    b = _flat(100)
    b[5] = Bar(b[5].t, 100, 102, 98, 100, 1, .5)
    assert sim(Market(b), T0, 1, 0.01, 0.01, 24, cost=0.0)["kind"] == "stop"


def test_value_area():
    h = np.array([10.0, 11, 12]); l = np.array([9.0, 10, 11]); v = np.array([1.0, 10, 1])
    val, vah, poc = value_area(h, l, v)
    assert val <= poc <= vah and 10 <= poc <= 11


def test_candidatos_causales():
    full = synthetic_1m(60, 5)
    m1 = Market(full)
    m2 = Market(full[: 1440 * 45])
    t_cut = int(m2.ah["t"][-5]) + H_MS
    for c1, c2 in zip(all_candidates(m1), all_candidates(m2)):
        for k in range(24 * 33, 24 * 33 + 24 * 11, 7):
            t = int(m2.ah["t"][0]) + k * H_MS
            if t <= t_cut:
                assert c1.señal(t) == c2.señal(t), c1.nombre


def test_harness_sin_solape_y_metricas():
    m = Market(synthetic_1m(90, 2))
    c = all_candidates(m)[2]
    tr = run_candidate(m, c, rr=2.0, horizon_h=48)
    assert tr and all(b["t"] > a["t_exit"] for a, b in zip(tr, tr[1:]))
    g = metrics(tr, 60)
    assert g["n"] == len(tr) and 0 <= g["pct_tp"] <= 1 and g["max_dd_r"] >= 0 and "cambios_dir_dia" in g


def test_permutacion_detecta_oraculo_y_no_azar():
    m = Market(synthetic_1m(60, 9))
    rng = np.random.default_rng(1)
    th = m.ah["t"]
    ora, ale = [], []
    for i in range(24, len(th) - 60, 9):
        t = int(th[i])
        j = int(np.searchsorted(m.a1["t"], t))
        d = 1 if m.a1["c"][j + 600] > m.a1["o"][j] else -1          # usa el futuro: oráculo (control positivo)
        ora.append(sim(m, t, d, 0.01, 0.01, 12))
        ale.append(sim(m, t, int(rng.choice([-1, 1])), 0.01, 0.01, 12))
    assert permutation_test(m, ora, 12, n_perm=500)["p_azar"] < 0.01
    assert permutation_test(m, ale, 12, n_perm=500)["p_azar"] > 0.05


def test_paseo_aleatorio_ningun_candidato_gana(tmp_path):
    rep = run(synthetic_1m(120, 3), False, n_perm=300)
    assert rep["datos_reales"] is False
    assert len(rep["candidatos"]) == 6
    assert not any(v["significativo_bonferroni"] for v in rep["candidatos"].values())
    assert all(v["walk_forward"]["meses_oos"] >= 1 for v in rep["candidatos"].values() if v["walk_forward"]["oos"]["n"])


def test_cli_sintetico_escribe_reporte(tmp_path):
    out = tmp_path / "r.json"
    main(["--synthetic", "--days", "75", "--perm", "100", "--only", "AB", "--out", str(out)])
    d = json.loads(out.read_text())
    assert d["datos_reales"] is False and set(k[0] for k in d["candidatos"]) == {"A", "B"}
