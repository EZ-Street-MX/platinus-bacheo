"""Regla P_seg en vivo (btcintel/autoplan.py; docs/research/replan.md)."""
from btcintel import autoplan as ap

T0 = 1_765_000_000_000 // 86_400_000 * 86_400_000 + 3_600_000   # 01:00 UTC de un día


def _plan(trigger=None, tipo="mercado", estado="esperando", vigente=True, pid=1, abierto=None):
    e = {"dir": 1, "entry": 100.0, "stop": 99.0, "tp1": 101.5, "tp2": 102.0, "rr1": 1.3, "costo_pct": 0.12,
         "tipo": tipo, "trigger": trigger, "estado": estado, "t_abierto": abierto}
    return {"disponible": True, "id": pid, "escenarios": [e], "vigente": vigente, "modo": "direccional"}


def _prob(p_tp):
    return lambda x, tp, st, lado, sg, h: p_tp if lado == "long" else 1 - p_tp


def test_ve_negativo_no_muestra():
    d = ap.decidir(ap.estado_nuevo(), _plan(), 100.0, 0.002, T0, _prob(0.40))
    assert not d["mostrar"] and d["ve_neto_pct"] < 0 and "comisiones" in d["motivo"]


def test_ve_positivo_muestra():
    d = ap.decidir(ap.estado_nuevo(), _plan(), 100.0, 0.002, T0, _prob(0.70))   # 0.7·1.5 − 0.3·1 − 0.12 = +0.63 %
    assert d["mostrar"] and abs(d["ve_neto_pct"] - 0.63) < 1e-6


def test_condicional_y_sin_prob_no_muestran():
    est = ap.estado_nuevo()
    assert not ap.decidir(est, _plan(trigger=100.5), 100.0, 0.002, T0, _prob(0.9))["mostrar"]
    assert not ap.decidir(est, _plan(), 100.0, None, T0, _prob(0.9))["mostrar"]
    assert not ap.decidir(est, _plan(), 100.0, 0.002, T0, lambda *a: None)["mostrar"]


def test_espera_30_min_tras_fin():
    est = ap.estado_nuevo()
    r = ap.registrar_fin(est, _plan(estado="stop", vigente=False, abierto=T0 - 60_000), 99.0, T0)
    assert r == -1.0 and est["racha"] == 1
    assert ap.registrar_fin(est, _plan(estado="stop", vigente=False, abierto=T0 - 60_000), 99.0, T0) is None   # una sola vez
    assert not ap.decidir(est, _plan(), 100.0, 0.002, T0 + 29 * 60_000, _prob(0.9))["mostrar"]
    assert ap.decidir(est, _plan(), 100.0, 0.002, T0 + 31 * 60_000, _prob(0.9))["mostrar"]


def test_pausa_tras_3_perdidas_hasta_medianoche():
    est = ap.estado_nuevo()
    for i in range(3):
        ap.registrar_fin(est, _plan(estado="stop", vigente=False, pid=i, abierto=T0), 99.0, T0 + i * 60_000)
    assert est["pausa_hasta"] == (T0 // 86_400_000 + 1) * 86_400_000
    d = ap.decidir(est, _plan(), 100.0, 0.002, T0 + 5 * 3_600_000, _prob(0.9))
    assert not d["mostrar"] and "Pausa" in d["motivo"]
    assert ap.decidir(est, _plan(), 100.0, 0.002, est["pausa_hasta"] + 1, _prob(0.9))["mostrar"]


def test_ganancia_reinicia_racha_y_no_activado_no_cuenta():
    est = ap.estado_nuevo()
    ap.registrar_fin(est, _plan(estado="stop", vigente=False, pid=1, abierto=T0), 99.0, T0)
    ap.registrar_fin(est, _plan(estado="obj1", vigente=False, pid=2, abierto=T0), 101.5, T0)
    assert est["racha"] == 0 and abs(est["r_dia"] - 0.3) < 1e-9
    ap.registrar_fin(est, _plan(tipo="limite", estado="caducado", vigente=False, pid=3), 100.0, T0)
    assert est["racha"] == 0 and abs(est["r_dia"] - 0.3) < 1e-9


def test_vigente_no_se_anota():
    est = ap.estado_nuevo()
    assert ap.registrar_fin(est, _plan(estado="abierto", vigente=True, abierto=T0), 100.0, T0) is None and est["fin_t"] is None


def test_motor_auto_tick_no_reemplaza_vigente_y_decide_al_terminar(monkeypatch):
    """Engine._auto_tick: con plan vigente no recalcula; terminado -> registra fin y aplica la puerta (VE<0 -> NO ENTRES)."""
    from types import SimpleNamespace
    from btcintel import engine as en
    from btcintel import primer_paso as pp
    monkeypatch.setattr(pp, "prob_tp_antes_stop", lambda x, tp, st, lado, *a, **k: {"prob": 0.4 if lado == "long" else 0.6})
    adoptados, calc = [], []
    st = SimpleNamespace(price=100.0, plan_boton=_plan(estado="abierto", abierto=T0), _posicion_abierta=lambda: None,
                         _calc_plan=lambda now: calc.append(now) or _plan(pid=now), _sigma_pp=lambda now, h: 0.002,
                         _adoptar=lambda p, now: adoptados.append(p))
    en.Engine._auto_tick(st, T0)
    assert st.auto["estado"] == "vigente" and not calc
    en.Engine._auto_tick(st, T0 + 60_000)                        # mismo bloque 5m: no hace nada
    st.plan_boton = _plan(estado="stop", vigente=False, abierto=T0)
    en.Engine._auto_tick(st, T0 + 300_000)
    assert st.auto["estado"] == "no_entres" and "Espera" in st.auto["motivo"] and st.auto["racha"] == 1 and not adoptados
    en.Engine._auto_tick(st, T0 + 35 * 60_000)
    assert st.auto["estado"] == "no_entres" and "comisiones" in st.auto["motivo"] and not adoptados
