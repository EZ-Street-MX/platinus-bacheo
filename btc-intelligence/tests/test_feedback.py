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
