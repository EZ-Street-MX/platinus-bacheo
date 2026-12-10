"""Lógica de políticas de re-plan (btcintel/research/replan_bt.py) con velas sintéticas."""
import numpy as np
import pytest
from btcintel.research import guarda_impulso as gi
from btcintel.research import replan_bt as rb

M = 60_000
T0 = 19675 * 86_400_000 + 3_600_000                         # 01:00 UTC, múltiplo de 5 min


def _velas(c):
    c = np.asarray(c, float)
    gi.A.clear()
    one = np.ones(len(c))
    gi.A.update(t=T0 + np.arange(len(c)) * float(M), o=c.copy(), h=c + 0.01, l=c - 0.01, c=c, v=one, bv=one)


def _rec(k5, acc=True, sg=0.003, gL=False, gS=False, d=1):
    e = {"dir": d, "tipo": "mercado", "entry": 100.0, "stop": 100.0 - d, "tp1": 100.0 + 2 * d,
         "trigger": None, "vale": "si", "soporte": 100.0 - 0.2 * d}
    return {"t": T0 + k5 * 5 * M, "px": 100.0, "sg15": sg, "acc": acc, "modo": "direccional", "esc": [e],
            "gL": gL, "gS": gS}


def test_vida_obj1_y_caduca():
    c = np.full(200, 100.0)
    c[15:] = 102.5
    _velas(c)
    assert rb.vida_plan(_rec(2))["res"] == "obj1"
    _velas(np.full(200, 100.0))
    v = rb.vida_plan(_rec(2))
    assert v["res"] == "caduca" and v["r"] == pytest.approx(-0.12 / 1.12, abs=1e-6)


def test_invalidado_por_cierre_5m():
    c = np.full(200, 100.0)
    c[12:] = 99.5                                         # debajo del soporte 99.8, encima del stop 99
    _velas(c)
    v = rb.vida_plan(_rec(2))
    assert v["res"] == "invalidado" and v["t_fin"] == T0 + 15 * M
    assert v["r"] == pytest.approx((-0.5 - 0.12) / 1.12, abs=1e-6)


def _serie(over=None):
    recs = [_rec(k, acc=(k == 2)) for k in range(2, 20)]
    for k, kw in (over or {}).items():
        recs[k - 2].update(kw)
    return recs


def test_p0_mantiene_p3_reemplaza_con_guarda_en_contra():
    _velas(np.full(400, 100.0))
    recs = _serie({4: {"gL": True}})
    s0, s3 = rb.simular(recs, "P0"), rb.simular(recs, "P3")
    assert s0["reemplazos"] == 0 and [x["res"] for x in s0["trades"]] == ["caduca"]
    assert s3["reemplazos"] == 1 and s3["trades"][0]["res"] == "reemplazo"
    assert s3["trades"][0]["t_fin"] == T0 + 20 * M
    assert s3["cambios"] == 2                              # adopción + paso a NO ENTRES
    assert s3["cf"][0] == pytest.approx(0.0, abs=1e-9)     # plano: salir ahora = mantener hasta caducar


def test_p1_salto_de_volatilidad():
    _velas(np.full(400, 100.0))
    assert rb.simular(_serie({3: {"sg15": 0.0061}}), "P1")["reemplazos"] == 1
    assert rb.simular(_serie({3: {"sg15": 0.0040}}), "P1")["reemplazos"] == 0


def test_p2_respeta_permanencia_minima():
    _velas(np.full(400, 100.0))
    prob = lambda x, tp, st, lado, sg, hora: 0.0 if lado == "long" else 1.0   # noqa: E731  VE muy negativo
    s = rb.simular(_serie(), "P2", prob_fn=prob)
    assert s["reemplazos"] == 1 and s["trades"][0]["t_fin"] == T0 + 20 * M      # no a los 5 min, sí a los 10


def test_condicional_entra_al_cierre_5m():
    c = np.full(200, 100.0)
    c[11] = 100.6                                          # cruza en un cierre 1m (min 12), no 5m
    c[12:14] = 100.3
    c[14] = 100.7                                          # cierre 5m (min 15) que cruza
    c[15:] = 100.7
    _velas(c)
    rec = _rec(2)
    rec["modo"], rec["esc"][0]["trigger"] = "condicional", 100.5
    v = rb.vida_plan(rec)
    assert v["t_act"] == T0 + 15 * M and v["ent"] == pytest.approx(100.7)


def test_pnull_y_pseg():
    _velas(np.full(400, 100.0))
    recs = [_rec(k) for k in range(2, 40)]
    assert rb.simular(recs, "Pnull")["trades"] == []
    s = rb.simular(recs, "Pseg", prob_fn=lambda *a: 0.5)    # VE bruto 0.5·2 − 0.5·1 = 0.5 % > 0.12 %
    t = [x["t"] for x in s["trades"]]
    assert t[0] == T0 + 10 * M and t[1] - (T0 + 40 * M) >= 30 * M     # caduca a los 40 min y espera 30 min
    neg = lambda x, tp, st, lado, sg, hora: 0.1 if lado == "long" else 0.9          # noqa: E731  VE < 0
    assert rb.simular(recs, "Pseg", prob_fn=neg)["trades"] == []


def test_pseg_pausa_tras_3_perdidas():
    c = np.full(400, 100.0)
    c[[12, 47, 82, 117, 152]] = 98.95                      # pinchazos al stop (99) y vuelta a 100
    _velas(c)
    s = rb.simular([_rec(k) for k in range(2, 60)], "Pseg", prob_fn=lambda *a: 0.5)
    assert len(s["trades"]) == 3 and all(x["r"] < 0 for x in s["trades"])
