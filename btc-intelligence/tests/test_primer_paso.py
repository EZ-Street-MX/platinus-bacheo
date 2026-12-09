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
