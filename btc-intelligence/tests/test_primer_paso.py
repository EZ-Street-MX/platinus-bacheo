import math

import numpy as np

from btcintel import primer_paso as pp


def _tabla(err=1.0):
    k = [0.5, 1.0, 1.5, 2.0, 3.0]
    p = [[pp.p_barrera(a, b) * 0.9 for b in k] for a in k]           # tabla SINTÉTICA (solo mecánica)
    fiab = {"bins": [{"bin": f"{i/10:.1f}-{(i+1)/10:.1f}", "p_media": 0.5, "freq": 0.5 + err / 100, "n": 5000} for i in range(10)],
            "max_err_pp": err}
    return {"k_grid": k, "horizontes_min": [15, 60, 240], "entrenado_hasta": "2025-12-01", "holdout": ["a", "b"],
            "simbolos": {"BTCUSDT": {"H": {"60": {"p": p, "n_origenes": 1234, "fiab_holdout": fiab}}}}}


def test_barrera_limites_y_simetria():
    assert abs(pp.p_barrera(1, 1, var_t=1e6) - 0.5) < 1e-6           # sin límite de tiempo: b/(a+b)
    assert abs(pp.p_barrera(1, 3, var_t=1e6) - 0.75) < 1e-6
    assert pp.p_barrera(3, 3) < 0.01                                 # 3 sigma en ambos lados: casi nunca
    assert pp.p_barrera(0.5, 1) > pp.p_barrera(1, 1) > pp.p_barrera(2, 1)


def test_barrera_vs_montecarlo():
    rng = np.random.default_rng(1)
    W = np.cumsum(rng.standard_normal((4000, 1000)) / math.sqrt(1000), 1)
    ta = np.where((W >= 1).any(1), (W >= 1).argmax(1), 10**6)
    tb = np.where((W <= -1).any(1), (W <= -1).argmax(1), 10**6)
    mc = np.mean((ta < tb) & (ta < 10**6))
    assert abs(mc - pp.p_barrera(1, 1)) < 0.03


def test_prob_en_nodo_e_interpolacion():
    tab = _tabla()
    s = 0.01
    r = pp.prob_tp_antes_stop(100.0, 100 * math.exp(s), 100 * math.exp(-s), "long", sigma=s, horizonte_min=60, tabla=tab)
    assert abs(r["prob"] - round(0.9 * pp.p_barrera(1, 1), 3)) < 1e-3
    assert r["n_hist"] == 1234 and r["calibracion_error_pp"] == 1.0
    r2 = pp.prob_tp_antes_stop(100.0, 100 * math.exp(-1.2 * s), 100 * math.exp(0.8 * s), "short", sigma=s, horizonte_min=60, tabla=tab)
    assert 0 < r2["prob"] < 1 and abs(r2["k_tp"] - 1.2) < 1e-3


def test_sin_calibracion_no_inventa():
    s = 0.01
    up, dn = 100 * math.exp(s), 100 * math.exp(-s)
    assert pp.prob_tp_antes_stop(100, up, dn, "long", sigma=s, horizonte_min=30, tabla=_tabla())["prob"] is None
    assert pp.prob_tp_antes_stop(100, up, dn, "long", sigma=s, horizonte_min=60, tabla=_tabla(err=4.0))["prob"] is None
    assert pp.prob_tp_antes_stop(100, 100 * math.exp(5 * s), dn, "long", sigma=s, horizonte_min=60, tabla=_tabla())["prob"] is None
    assert pp.prob_tp_antes_stop(100, up, dn, "long", rango_pronosticado=0.02, tabla=_tabla())["prob"] is None
    assert pp.prob_tp_antes_stop(100, dn, up, "long", sigma=s, tabla=_tabla())["prob"] is None       # lados invertidos
    assert pp.prob_tp_antes_stop(100, up, dn, "long", sigma=s, simbolo="XRPUSDT", tabla=_tabla())["prob"] is None


def test_tabla_versionada_si_existe():
    t = pp.cargar()
    if t is None:
        return
    for s in t["simbolos"].values():
        for h in s["H"].values():
            p = np.asarray(h["p"])
            assert p.shape == (len(t["k_grid"]),) * 2 and ((p >= 0) & (p <= 1)).all()
            assert (np.diff(p, axis=0) <= 0.02).all()                 # tp más lejos -> menor prob (tolerancia ruido)


def test_estrato_hora_sin_g_y_mala_calibracion_devuelve_none():
    tab = _tabla()
    est = {f"tercil_sigma_{i}": 1.0 for i in range(3)} | {f"hora4h_{i}": (8.0 if i == 3 else 1.0) for i in range(6)}
    tab["simbolos"]["BTCUSDT"]["H"]["60"].update({"err_estratos_holdout_pp": est, "g": {"usar": False, "log_sigma_cortes": [-6, -5]}})
    s = 0.01
    args = (100.0, 100 * math.exp(s), 100 * math.exp(-s), "long")
    assert pp.prob_tp_antes_stop(*args, sigma=s, horizonte_min=60, hora_utc=13, tabla=tab)["prob"] is None
    r = pp.prob_tp_antes_stop(*args, sigma=s, horizonte_min=60, hora_utc=2, tabla=tab)
    assert r["prob"] is not None and r["calibracion_error_pp"] >= 1.0


def test_sigma_horizonte_sin_modelo_o_datos():
    assert pp.sigma_horizonte({"t": [0], "h": [1], "l": [1], "c": [1]}, 60, tabla=_tabla()) is None


# ---- v2 (2026-12-09): rejilla 0.2-4, celdas elegidas SOLO con dev, fiabilidad con todos los bins ----
def _tabla_v2(fuentes):
    k = [0.2, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0]
    p = [[pp.p_barrera(a, b) * 0.9 for b in k] for a in k]
    pg = [[[0.77] * len(k)] * len(k)] * 18                           # g SINTÉTICA constante (solo mecánica)
    fiab = {"bins": [{"bin": "0.1-0.2", "p_media": 0.15, "freq": 0.16, "n": 5000}], "max_err_pp": 1.0}
    cel = [{"fuente": f, "err_dev_pp": 1.0, "err_holdout_pp": 1.5, "holdout_independiente": f != "g", "motivo": "x"} for f in fuentes]
    h = {"p": p, "n_origenes": 1234, "fiab_holdout": fiab, "fiab_dev": fiab, "celdas": cel,
         "g": {"usar": True, "log_sigma_cortes": [-6.0, -5.0], "p": pg, "n_min_celda": 300}}
    return {"k_grid": k, "horizontes_min": [15, 60, 240], "simbolos": {"BTCUSDT": {"H": {"60": h}}}}


def test_v2_celdas_y_rejilla_ampliada():
    f = ["a1"] * 18
    f[1 * 6 + 3], f[1 * 6 + 2] = None, "g"                            # sigma=e^-5.5 -> tercil 1
    tab, s = _tabla_v2(f), math.exp(-5.5)
    args = (100.0, 100 * math.exp(0.25 * s), 100 * math.exp(-0.2 * s), "long")    # k_stop 0.2: antes None (rejilla 0.5-3)
    assert pp.prob_tp_antes_stop(*args, sigma=s, horizonte_min=60, tabla=tab)["prob"] is not None
    assert pp.prob_tp_antes_stop(*args, sigma=s, horizonte_min=60, hora_utc=13, tabla=tab)["prob"] is None   # celda sin calibrar
    rg = pp.prob_tp_antes_stop(*args, sigma=s, horizonte_min=60, hora_utc=9, tabla=tab)
    assert abs(rg["prob"] - 0.77) < 0.01 and rg["holdout_independiente"] is False and rg["calibracion_error_pp"] == 1.5
    ra = pp.prob_tp_antes_stop(*args, sigma=s, horizonte_min=60, hora_utc=1, tabla=tab)
    assert ra["prob"] is not None and abs(ra["prob"] - 0.77) > 0.05 and ra["holdout_independiente"] is True
    a_fuera = (100.0, 100 * math.exp(0.15 * s), 100 * math.exp(-1 * s), "long")
    assert pp.prob_tp_antes_stop(*a_fuera, sigma=s, horizonte_min=60, tabla=tab)["prob"] is None


def test_respaldo_marginal_honesto():
    f = ["a1"] * 18
    f[1 * 6 + 3], f[1 * 6 + 2] = None, None
    tab, s = _tabla_v2(f), math.exp(-5.5)
    c = tab["simbolos"]["BTCUSDT"]["H"]["60"]["celdas"]
    c[9].update(err_marginal_dev_pp=1.2, err_marginal_holdout_pp=3.4)    # hora 12-16 -> bloque 3
    c[8].update(err_marginal_dev_pp=5.0, err_marginal_holdout_pp=1.0)    # hora 8-12 -> bloque 2: > 4 pp -> None
    args = (100.0, 100 * math.exp(0.25 * s), 100 * math.exp(-0.2 * s), "long")
    r = pp.prob_tp_antes_stop(*args, sigma=s, horizonte_min=60, hora_utc=13, tabla=tab)
    m = pp.prob_tp_antes_stop(*args, sigma=s, horizonte_min=60, tabla=tab)
    assert r["prob"] == m["prob"] and r["aprox"] is True and r["calibracion_error_pp"] == 3.4   # max(dev, holdout)
    assert r["fuente"] == "marginal (sin ajuste por hora)"
    r2 = pp.prob_tp_antes_stop(*args, sigma=s, horizonte_min=60, hora_utc=9, tabla=tab)
    assert r2["prob"] is None and "respaldo marginal" in r2["motivo"]
    ok = pp.prob_tp_antes_stop(*args, sigma=s, horizonte_min=60, hora_utc=1, tabla=tab)
    assert "aprox" not in ok                                           # celda calibrada: sin respaldo


def test_v2_eleccion_de_celdas_solo_con_dev():
    from btcintel.research import primer_paso_bt as bt

    def c(a1, g, ba=0.11, bg=0.10):
        return {"n_origenes": 1000, "a1": a1, "g": g, "brier_a1": ba, "brier_g": bg}
    dev = {"celdas": {"0": c(1.0, 3.0), "1": c(3.0, 1.0), "2": c(3.0, 3.0), "3": c(1.0, 1.0, bg=0.12)} | {str(i): c(1, 1) for i in range(4, 18)}}
    hold = {"celdas": {"0": c(1.0, 0.5), "1": c(0.5, 2.5), "2": c(0.1, 0.1), "3": c(1.0, 1.0)} | {str(i): c(1, 1) for i in range(4, 18)}}
    cel = bt.elegir_celdas(dev, hold)
    assert cel[0]["err_marginal_dev_pp"] == 1.0 and cel[0]["err_marginal_holdout_pp"] == 1.0   # error de la marginal por celda
    assert cel[0]["fuente"] == "a1"                                   # g mejor en holdout pero falla en dev: no se elige
    assert cel[1]["fuente"] is None and cel[1]["fuente_dev"] == "g"   # elegida en dev, el holdout la rechaza
    assert cel[2]["fuente"] is None                                   # holdout perfecto no rescata una celda que falla en dev
    assert cel[3]["fuente"] == "a1"                                   # g calibra pero su Brier dev es peor
    assert cel[4]["fuente"] == "g" and cel[4]["holdout_independiente"] is False


def test_v2_fiabilidad_reporta_todos_los_bins():
    from btcintel.research import primer_paso_bt as bt
    rng = np.random.default_rng(0)
    p = np.r_[np.full(5000, 0.15), np.full(300, 0.55), np.full(50, 0.95)]
    y = rng.random(len(p)) < np.r_[np.full(5000, 0.15), np.full(300, 0.55), np.full(50, 0.5)]
    r = bt.reliability(p, y, grupos=np.arange(len(p)) // 100)
    assert [b["bin"] for b in r["bins"]] == ["0.1-0.2", "0.5-0.6", "0.9-1.0"]     # n=300 y n=50 también se reportan
    assert all(len(b["ic95_pp"]) == 2 for b in r["bins"])
    assert r["max_err_pp"] < 15 < r["max_err_todos_pp"]                 # el bin n=50 (0.95 vs ~0.5) no entra al máximo (n < 200)
    assert bt.reliability(p[-50:], y[-50:])["max_err_pp"] == 99.0       # ningún bin con n >= 200
