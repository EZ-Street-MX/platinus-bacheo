from btcintel.bars import Bar
from btcintel.research.harness import COST, FEE_MAKER, Market, limit_fill, synthetic_1m
from btcintel.research.variants import VARIANTES, V, regimen_ok, run, sim_v, wf_select

T0 = 1_700_000_000_000 - 1_700_000_000_000 % 86_400_000


def _bars(rows):
    return [Bar(T0 + k * 60_000, o, h, l, c, 1.0, 0.5) for k, (o, h, l, c) in enumerate(rows)]


def _flat(n, px=100.0):
    return [(px, px, px, px)] * n


def test_limite_fill_toque_estricto_y_expira():
    rows = _flat(50)
    rows[10] = (100, 100, 99.0, 99.5)
    m = Market(_bars(rows))
    assert limit_fill(m, T0, 1, 99.0, 50) is None            # solo toca, no cruza
    assert limit_fill(m, T0, 1, 99.5, 50) == 10
    assert limit_fill(m, T0, 1, 99.5, 10) is None            # expira antes
    assert limit_fill(m, T0, -1, 100.5, 50) is None


def test_sim_v_limite_maker_y_tp_maker():
    rows = _flat(400)
    rows[10] = (100, 100, 98.0, 99.0)                         # fill del límite 99 (long)
    rows[20] = (99, 100.5, 99, 100)                           # tp rr2*sp(1 %) = 101 -> no; ajustamos
    rows[20] = (99, 101.5, 99, 101)
    m = Market(_bars(rows))
    v = V("t", limit=True, pb_atr=0.5, rr=2.0, horizon_h=2)
    r = sim_v(m, T0, 1, 100.0, 0.01, 2.0, v)                  # límite = 100 - 0.5*2 = 99
    assert r["fill"] == 99.0 and r["kind"] == "stop" or r["kind"] == "tp"
    # stop 1 % = 98.01; la vela de fill llega a 98.0 -> stop en la misma vela del fill (conservador)
    assert r["kind"] == "stop"
    rows[10] = (100, 100, 98.5, 99.0)                         # fill sin tocar stop 98.01
    r = sim_v(Market(_bars(rows)), T0, 1, 100.0, 0.01, 2.0, v)
    assert r["kind"] == "tp" and abs(r["net_pct"] - (0.02 - 2 * FEE_MAKER)) < 1e-9
    assert abs(r["net_r"] - r["net_pct"] / 0.01) < 1e-9
    v2 = V("t", limit=True, pb_atr=5.0, horizon_h=2)          # límite 90: nunca llena
    assert sim_v(Market(_bars(rows)), T0, 1, 100.0, 0.01, 2.0, v2)["unfilled"] is True


def test_sim_v_mercado_usa_costo_taker():
    m = Market(_bars(_flat(400)))
    r = sim_v(m, T0, 1, 100.0, 0.01, 1.0, V("t", horizon_h=1))
    assert r["kind"] == "time" and abs(r["net_pct"] + 2 * COST) < 1e-12


def test_chandelier_sube_y_no_retrocede():
    rows = _flat(300)
    for k in range(5, 60):                                    # tendencia alcista suave
        px = 100 + 0.1 * (k - 4)
        rows[k] = (px - 0.05, px + 0.05, px - 0.05, px)
    for k in range(60, 300):                                  # luego cae
        px = 105.9 - 0.2 * (k - 60)
        rows[k] = (px + 0.2, px + 0.2, px - 0.05, px)
    m = Market(_bars(rows))
    v = V("c", stop_atr=None, rr=None, trail_atr=3.0, horizon_h=4)
    r = sim_v(m, T0, 1, 100.0, 0.02, 0.5, v)                  # stop inicial 98; trail = máximo - 1.5
    assert r["kind"] == "stop" and r["gross_r"] > 0           # salió por trailing con ganancia, no por el stop inicial
    assert r["fill"] * (1 + r["gross_r"] * 0.02) > 104        # cerca del máximo (105.95) menos ~1.5
    fijo = sim_v(m, T0, 1, 100.0, 0.02, 0.5, V("f", rr=None, horizon_h=4))
    assert fijo["gross_r"] < r["gross_r"]                     # con stop fijo termina peor que con trailing


def test_regimen_exige_eficiencia_y_tsmom():
    m = Market(synthetic_1m(10, 1))
    i = len(m.ah["c"])
    assert isinstance(regimen_ok(m, i, 1), bool)
    base = [(100 + 0.1 * k,) * 3 + (100 + 0.1 * k,) for k in range(24 * 60 * 3)]
    bars = _bars([(o, o + .01, o - .01, c) for o, _, _, c in base])
    mm = Market(bars)
    ii = len(mm.ah["c"])
    assert regimen_ok(mm, ii, 1) and not regimen_ok(mm, ii, -1)
    chop = [100 + (k % 120 < 60) * 1.0 for k in range(24 * 60 * 3)]
    mc = Market(_bars([(p, p, p, p) for p in chop]))
    assert not regimen_ok(mc, len(mc.ah["c"]), 1) and not regimen_ok(mc, len(mc.ah["c"]), -1)   # serrucho: ER bajo


def test_wf_select_y_run_sintetico_sin_ganadores():
    runs = {"a": [{"t": T0 + k * 86_400_000 * 10, "t_exit": T0 + k * 86_400_000 * 10 + 1, "net_r": 0.5, "net_pct": .005, "kind": "tp", "d": 1} for k in range(40)],
            "b": [{"t": T0 + k * 86_400_000 * 10, "t_exit": T0 + k * 86_400_000 * 10 + 1, "net_r": -0.5, "net_pct": -.005, "kind": "stop", "d": 1} for k in range(40)]}
    w = wf_select(runs, min_train=2)
    assert w["oos"]["n"] > 0 and all(x["variante"] == "a" for x in w["por_mes"])
    rep = run(synthetic_1m(100, 4), False)
    assert rep["configuraciones_probadas"] == 3 * len(VARIANTES)
    assert not any(vv["pasa_bonferroni"] for c in rep["candidatos"].values() for vv in c["variantes"].values())
    assert not any(c["walk_forward"]["pasa_bonferroni"] for c in rep["candidatos"].values())
