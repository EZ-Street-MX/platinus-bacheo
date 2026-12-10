"""Aprendizaje: conformal acotado y convergente, encogimiento, persistencia y resolución con velas."""
import sqlite3

import numpy as np
from btcintel import feedback as fb
from btcintel import analizar as az


def test_aci_acota_y_converge():
    rng = np.random.default_rng(0)
    assert fb.aci_factor([1] * 10) == 1.0                                   # n pequeño: no se mueve
    assert fb.aci_factor([1] * 5000) == fb.F_MAX                            # siempre fuera: tope
    assert abs(fb.aci_factor([0] * 5000) - fb.F_MIN) < 1e-9                 # nunca fuera: piso
    # abanico demasiado estrecho (cobertura real ~66 %): con factor f la tasa de fallo es P(|z|>1.28*... / f)
    z = rng.standard_normal(20000)
    f, errs = 1.0, []
    for x in z:
        e = int(abs(x) > 0.95 * f)                                           # nominal 80 % necesitaría 1.28
        errs.append(e)
        f = fb.aci_factor(errs[-fb.VENTANA:])
    assert 1.2 < f <= 1.5 and 0.76 < 1 - np.mean(errs[-5000:]) < 0.84


def test_encogimiento_n_pequeno_no_mueve():
    tr = [{"dir": 1, "s": 0.5, "f": -0.5, "r_net": 1.0} for _ in range(29)]
    p = fb.pesos_plan(tr)
    assert p["pesos"] == {"sesgo": 0.6, "flujo": 0.4} and p["estado"].startswith("aprendiendo 29/30")


def test_pesos_con_evidencia_acotados():
    tr = [{"dir": 1, "s": 0.5, "f": -0.5, "r_net": 1.0} for _ in range(60)]    # sesgo acierta siempre, flujo nunca
    p = fb.pesos_plan(tr)
    assert 0.6 < p["pesos"]["sesgo"] <= 0.8 and abs(sum(p["pesos"].values()) - 1) < 1e-9
    assert p["componentes"]["flujo"]["peor_azar"] is True
    azar = [{"dir": 1, "s": 0.5, "f": 0.5, "r_net": 1.0 if i % 2 else -1.0} for i in range(60)]
    assert abs(fb.pesos_plan(azar)["pesos"]["sesgo"] - 0.6) < 0.02


def _bars(n=400, t0=0):
    t = t0 + np.arange(n) * 60_000
    c = np.full(n, 100.0)
    return {"t": t, "h": c + 0.1, "l": c - 0.1, "c": c}


def test_rango_persistencia_y_resolucion(tmp_path):
    db = sqlite3.connect(tmp_path / "x.sqlite")
    fb.ensure(db)
    t0 = 60_000 * 10
    rg = {"horizontes": {"15m": {"cierre": [99, 99.5, 100, 100.5, 101], "px": 100}, "1h": {"cierre": [101, 101.2, 101.5, 101.8, 102], "px": 100}}}
    assert fb.rango_registrar(db, t0, rg) == 2 and fb.rango_registrar(db, t0 + 1000, rg) == 0
    a = _bars(t0=0)
    assert fb.rango_resolver(db, a, t0 + 3_600_000 + 60_000) == 2
    db.close()
    db = sqlite3.connect(tmp_path / "x.sqlite")                             # sobrevive reinicio
    assert fb.rango_estado(db, "15m")["n"] == 1 and fb.rango_estado(db, "1h")["n"] == 1
    assert db.execute("SELECT dentro FROM fb_rango WHERE h='15m'").fetchone()[0] == 1
    assert db.execute("SELECT dentro FROM fb_rango WHERE h='1h'").fetchone()[0] == 0


def test_plan_persistencia_y_resolucion(tmp_path):
    db = sqlite3.connect(tmp_path / "p.sqlite")
    fb.ensure(db)
    e = az.lado(1, 100.0, [], 1.0, 10.0)
    plan = {"disponible": True, "id": 60_000, "t": 60_000, "modo": "direccional", "componentes": {"sesgo": 0.4, "flujo": 0.2},
            "escenarios": [{**e, "trigger": None}]}
    assert fb.plan_guardar(db, plan) == 1 and fb.plan_guardar(db, plan) == 0
    a = _bars(600)
    a["h"][5] = 100 + e["tp1"] - 100 + 0.01                                     # toca objetivo 1 (no obj 2)
    assert fb.plan_resolver(db, a, 60_000 + fb.EXPIRA_MS * 2) == 1
    r = db.execute("SELECT resultado, r_net, mfe FROM fb_plan").fetchone()
    assert r[0] == "g1" and r[1] == e["rr1"] and r[2] > 0
    ap = fb.aprendizaje(db)
    assert ap["plan"]["estado"].startswith("aprendiendo 1/30") and ap["rango"]["1h"]["factor"] == 1.0


def test_resolver_stop_primero():
    e = {**az.lado(1, 100.0, [], 1.0, 10.0), "trigger": None}
    a = _bars(50)
    a["l"][3] = e["stop"] - 0.1
    a["h"][3] = e["tp1"] + 1
    r = fb.resolver_lado(e, a, 0, 10 * 3_600_000)
    assert r["resultado"] == "stop" and r["r_net"] == -1.0


def test_rango_resuelve_con_t0_no_alineado(tmp_path):
    """En vivo t0=now_ms() no cae en el minuto: antes nunca se resolvía (auditoría)."""
    db = sqlite3.connect(tmp_path / "u.sqlite")
    fb.ensure(db)
    t0 = 60_000 * 10 + 37_123
    rg = {"horizontes": {"15m": {"cierre": [99, 99.5, 100, 100.5, 101], "px": 100}}}
    assert fb.rango_registrar(db, t0, rg) == 1
    assert fb.rango_resolver(db, _bars(t0=0), t0 + 3_600_000) == 1
    assert fb.rango_estado(db, "15m")["n"] == 1


# ---- probabilidades mostradas (prob_tp1 del plan y semáforo) ----
def _a1(n=40, t0=1_700_000_040_000, px=100.0, mov=None):
    t = t0 + np.arange(n) * 60_000
    o = np.full(n, px); h = o + 0.1; l = o - 0.1; c = o.copy()
    for i, (hh, ll) in (mov or {}).items():
        h[i], l[i] = hh, ll
    return {"t": t, "o": o, "h": h, "l": l, "c": c}


T0 = 1_700_000_040_000 - 60_000 + 25_000          # no alineado al minuto: la 1ª vela completa es 1_700_000_040_000


def test_tp1_primero_t0_no_alineado():
    a = _a1(mov={3: (101.0, 99.9)})
    assert fb.resolver_tp1(a, T0, T0 + 600_000, 1, 101.0, 99.0, 1_800_000) == (1, "tp1")


def test_tp1_stop_primero_y_misma_vela_cuenta_stop():
    assert fb.resolver_tp1(_a1(mov={2: (100.1, 98.9)}), T0, T0 + 600_000, 1, 101.0, 99.0, 1_800_000) == (0, "stop")
    assert fb.resolver_tp1(_a1(mov={2: (101.1, 98.9)}), T0, T0 + 600_000, 1, 101.0, 99.0, 1_800_000) == (0, "stop")
    assert fb.resolver_tp1(_a1(mov={2: (100.1, 98.9)}), T0, T0 + 600_000, -1, 99.0, 101.0, 1_800_000) == (1, "tp1")


def test_tp1_ninguno_y_abierto_y_vela_en_curso():
    a = _a1()
    assert fb.resolver_tp1(a, T0, T0 + 10 * 60_000, 1, 101.0, 99.0, 900_000) is None            # horizonte sin vencer
    assert fb.resolver_tp1(a, T0, T0 + 20 * 60_000, 1, 101.0, 99.0, 900_000) == (0, "ninguno")
    a2 = _a1(mov={5: (101.5, 99.9)})                                                            # vela 5 aún en curso: no cuenta
    assert fb.resolver_tp1(a2, T0, a2["t"][5] + 30_000, 1, 101.0, 99.0, 900_000) is None


def test_semaforo_resuelve_con_t0_no_alineado():
    a = _a1(n=40, mov={3: (100.6, 99.95)})
    t0 = a["t"][0] - 20_000                                                                     # alinea hacia arriba: vela 0
    assert fb.resolver_sem(a, t0, t0 + 14 * 60_000, 0.5) is None                                # aún no vence
    assert fb.resolver_sem(a, t0, t0 + 16 * 60_000, 0.5) == 1
    assert fb.resolver_sem(a, t0, t0 + 16 * 60_000, 0.9) == 0


def test_persistencia_y_calibracion_descalibrado():
    db = sqlite3.connect(":memory:")
    fb.ensure(db); fb.ensure(db)
    plan = {"disponible": True, "t": T0, "prob_tp1": {"prob": 0.7, "horizonte_min": 15},
            "escenarios": [{"dir": 1, "tipo": "mercado", "entry": 100.0, "tp1": 101.0, "stop": 99.0}]}
    assert fb.prob_plan_registrar(db, plan) == 1 and fb.prob_plan_registrar(db, plan) == 0
    assert fb.prob_resolver(db, _a1(mov={3: (101.0, 99.9)}), T0 + 600_000) == 1
    assert db.execute("SELECT y FROM fb_prob").fetchone()[0] == 1
    ok = [(0.7, int(i % 10 < 7)) for i in range(150)]
    assert fb.calibracion(ok)["estado"] == "calibrado"
    rota = fb.calibracion([(0.8, int(i % 10 < 4)) for i in range(150)])                         # prometía 80 %, cumple 40 %
    assert rota["estado"] == "descalibrado" and rota["mostrar"] is False
    assert fb.calibracion(ok[:50])["estado"] == "aprendiendo 50/100"
    assert fb.reentreno_pedido({"tp1": rota, "sem": fb.calibracion(ok)}) == {"pedir": True, "modelos": ["primer_paso"]}
    assert "calibracion" in fb.aprendizaje(db)


def test_condicional_entra_al_cierre_que_cruza():
    """El condicional se llena al cierre que dispara, no al trigger (no regala la diferencia)."""
    a = _bars(400)
    e = {"dir": 1, "entry": 100.0, "stop": 99.0, "tp1": 102.0, "tp2": 104.0, "rr1": 2.0, "rr2": 4.0, "trigger": 100.0, "tipo": "condicional", "costo_pct": 0.0}
    a["c"][2] = 100.5; a["h"][2] = 100.6
    a["h"][5] = 102.1
    r = fb.resolver_lado(e, a, 0, 10 * 3_600_000)
    assert r["resultado"] == "g1" and abs(r["r_net"] - (102.0 - 100.5) / (100.5 - 99.0)) < 1e-6


def test_rango_5m_se_revisa(tmp_path):
    """El pronóstico de 5 min (el que se ve en la gráfica de 1m) también se guarda y se comprueba con el precio real."""
    db = sqlite3.connect(tmp_path / "x.sqlite")
    fb.ensure(db)
    t0 = 60_000 * 10
    rg = {"horizontes": {"5m": {"cierre": [99.5, 99.8, 100, 100.2, 100.5], "px": 100}}}
    assert fb.rango_registrar(db, t0, rg) == 1
    assert fb.rango_resolver(db, _bars(t0=0), t0 + 300_000 + 60_000) == 1
    e = fb.rango_estado(db, "5m")
    assert e["n"] == 1 and e["n_reciente"] == 1 and e["aciertos_recientes"] == 1 and e["cobertura_reciente"] is None
