"""Lógica de políticas de re-plan (btcintel/research/replan_bt.py) con velas sintéticas."""
import numpy as np
import pytest

from btcintel.research import guarda_impulso as gi
from btcintel.research import replan_bt as rb

M = 60_000
T0 = 1_700_000_100_000 - (1_700_000_100_000 % (5 * M))     # múltiplo de 5 min


def _velas(c):
    c = np.asarray(c, float)
    gi.A.clear()
    gi.A.update(t=T0 + np.arange(len(c)) * float(M), o=c.copy(), h=c + 0.01, l=c - 0.01, c=c, v=np.ones(len(c)), bv=np.ones(len(c)))


def _rec(k5, acc=True, sg=0.003, gL=False, gS=False, d=1):
    e = {"dir": d, "tipo": "mercado", "entry": 100.0, "stop": 100.0 - d, "tp1": 100.0 + 2 * d, "trigger": None,
         "vale": "si", "soporte": 100.0 - 0.2 * d}
    return {"t": T0 + k5 * 5 * M, "px": 100.0, "sg15": sg, "acc": acc, "modo": "direccional", "esc": [e], "gL": gL, "gS": gS}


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
    assert s3["reemplazos"] == 1 and s3["trades"][0]["res"] == "reemplazo" and s3["trades"][0]["t_fin"] == T0 + 20 * M
    assert s3["cambios"] == 2                              # adopción + paso a NO ENTRES
    assert s3["cf"][0] == pytest.approx(0.0, abs=1e-9)     # plano: salir ahora = mantener hasta caducar


def test_p1_salto_de_volatilidad():
    _velas(np.full(400, 100.0))
    assert rb.simular(_serie({3: {"sg15": 0.0061}}), "P1")["reemplazos"] == 1
    assert rb.simular(_serie({3: {"sg15": 0.0040}}), "P1")["reemplazos"] == 0


def test_p2_respeta_permanencia_minima():
    _velas(np.full(400, 100.0))
    prob = lambda x, tp, st, lado, sg, hora: 0.0 if lado == "long" else 1.0   # LONG vigente: VE muy negativo  # noqa: E731
    s = rb.simular(_serie(), "P2", prob_fn=prob)
    assert s["reemplazos"] == 1 and s["trades"][0]["t_fin"] == T0 + 20 * M      # no a los 5 min, sí a los 10
