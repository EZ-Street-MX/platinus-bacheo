"""Botón "Analizar ahora": siempre plan, números coherentes, estable sin cambio de mercado, seguimiento de stop/objetivo."""
import time

import pytest
from btcintel import analizar as az

PX = 100_000.0
Z = {"5m": [{"desde": 99_700.0, "hasta": 99_800.0, "tipo": "soporte", "fuerza": 0.6, "razones": ["VWAP", "H1"], "toques": 1, "roto": False},
            {"desde": 100_450.0, "hasta": 100_550.0, "tipo": "resistencia", "fuerza": 0.6, "razones": ["1000"], "toques": 0, "roto": False}],
     "1m": [{"desde": 100_900.0, "hasta": 101_000.0, "tipo": "resistencia", "fuerza": 0.5, "razones": ["sesion"], "toques": 0, "roto": False}]}
ATR = 120.0
COST = 10.0


def run(sc, micro=Z, atr=ATR, flujo=0.0, **kw):
    return az.analizar(PX, {"score": sc, "reasons": ["motivo"]}, {"score": flujo, "razones": []}, micro, atr, COST,
                       extras_up=[(101_800.0, "nivel clave")], extras_dn=[(98_500.0, "nivel clave")], now_ms=1, **kw)


def coherente(e):
    d, c = e["dir"], e["entry"] * COST / 1e4
    assert d * (e["entry"] - e["stop"]) > 0, "stop del lado correcto"
    assert d * (e["tp1"] - e["entry"]) > 0 and d * (e["tp2"] - e["tp1"]) > 0, "objetivos más allá de la entrada y obj2 > obj1"
    assert e["rr1"] > 0 and e["rr2"] > 0
    assert d * (e["entry"] - e["stop"]) >= 0.99 * ATR - 0.1, "stop >= ~1 ATR 5m"


@pytest.mark.parametrize("sc", [0.9, 0.3, 0.1, -0.1, -0.3, -0.9])
def test_direccional_coherente(sc):
    p = run(sc)
    assert p["modo"] == "direccional" and p["dir"] == (1 if sc > 0 else -1) and len(p["escenarios"]) == 1
    coherente(p["escenarios"][0])
    assert p["fuerza"] in ("débil", "media", "fuerte") and len(p["razones"]) <= 3


def test_fuerza_por_magnitud():
    assert run(0.2)["fuerza"] == "débil" and run(0.5)["fuerza"] == "media" and run(1.0)["fuerza"] == "fuerte"


@pytest.mark.parametrize("micro,atr", [(Z, ATR), ({"5m": [], "1m": []}, ATR), (None, None)])
@pytest.mark.parametrize("sc", [0.0, 0.02, 0.5, -0.5])
def test_siempre_hay_plan(sc, micro, atr):
    p = run(sc, micro, atr)
    assert p["disponible"] and p["escenarios"]
    for e in p["escenarios"]:
        coherente(e) if atr else (e["dir"] * (e["entry"] - e["stop"]) > 0 and e["rr1"] > 0)
    if abs(sc) < az.UMBRAL_INCL:
        assert p["modo"] == "condicional" and {e["dir"] for e in p["escenarios"]} == {1, -1}
        assert all(e["condicion"] and e["trigger"] for e in p["escenarios"])
        lg = next(e for e in p["escenarios"] if e["dir"] == 1)
        if micro is Z:
            assert lg["entry"] == 100_550.0 and "100,550" in lg["condicion"]   # rompe la resistencia micro más cercana


def test_entrada_limite_en_zona_a_favor():
    p = run(0.5)                                   # LONG: soporte 99.700-99.800 a 200 de distancia (1.7 ATR) -> mercado
    assert p["escenarios"][0]["tipo"] == "mercado"
    z = {"5m": [{**Z["5m"][0], "hasta": 99_900.0}], "1m": []}
    e = run(0.5, z)["escenarios"][0]               # a 100 (0.83 ATR) -> límite en el borde
    assert e["tipo"] == "límite" and e["entry"] == 99_900.0 and e["estado"] == "esperando"


def test_estable_sin_cambio_de_mercado():
    a, b = run(0.4), run(0.4)
    assert a == b
    a, b = run(0.0), run(0.0)
    assert a == b


def test_prob_solo_si_hay_funcion_y_costos_visibles():
    assert "prob" not in run(0.5)
    p = run(0.5, prob_fn=lambda tp1, st: {"p_obj1": 40, "p_stop": 55, "horizonte": "1h", "calibrado": True})
    assert p["prob"]["p_obj1"] == 40
    assert p["aviso"] and "ventaja" in p["aviso"]


def test_seguimiento_stop_y_objetivo():
    p = run(0.5)
    e = p["escenarios"][0]
    az.seguir(p, PX, now_ms=2)
    assert p["estado"] == "abierto" and p["resultado"] is None
    az.seguir(p, e["tp1"] + 1, now_ms=3)
    assert p["estado"] == "obj1" and p["resultado"]["estado"] == "obj1"
    az.seguir(p, e["stop"] - 1, now_ms=4)                       # tras obj1 el stop no lo convierte en "stop"
    assert p["estado"] == "obj1"
    q = run(-0.5)
    az.seguir(q, PX + 1)
    az.seguir(q, q["escenarios"][0]["stop"] + 1)
    assert q["estado"] == "stop" and q["resultado"]["dir_name"] == "SHORT"


def test_condicional_dispara_con_cierre_5m():
    p = run(0.0)
    az.seguir(p, PX, close5=PX)
    assert p["estado"] == "esperando"
    X = next(e for e in p["escenarios"] if e["dir"] == 1)["trigger"]
    az.seguir(p, X + 5, close5=X - 1)                           # tocó pero no cerró 5m arriba: sigue esperando
    assert p["estado"] == "esperando"
    az.seguir(p, X + 5, close5=X + 2)
    assert p["estado"] == "abierto" and any(e["estado"] == "cancelado" for e in p["escenarios"])


def test_api_analizar_sim(tmp_path, monkeypatch):
    monkeypatch.setenv("BTCI_MODE", "sim")
    monkeypatch.setenv("BTCI_DB", str(tmp_path / "s.sqlite"))
    from fastapi.testclient import TestClient
    from btcintel.config import Settings
    from btcintel.server import create_app
    with TestClient(create_app(Settings())) as c:
        time.sleep(3)
        p = c.post("/api/analizar").json()
        assert p["disponible"] and p["modo"] in ("direccional", "condicional", "posicion")
        if p["modo"] == "posicion":                             # la cuenta demo de sim tiene posición: guía para ella
            assert p["guia"]["accion"] in ("salir", "mover_stop", "poner_stop", "mantener") and p["escenarios"] == []
        else:
            assert p["escenarios"]
        for e in p["escenarios"]:
            assert e["dir"] * (e["entry"] - e["stop"]) > 0 and e["dir"] * (e["tp1"] - e["entry"]) > 0 and e["rr1"] > 0
        assert p.get("prob") is None                            # sim: rangecast no aplica (no hay validación real)
        assert c.get("/api/snapshot").json()["analisis"]["id"] == p["id"]    # queda fijo en el snapshot
        assert c.post("/api/analizar").json()["modo"] in ("direccional", "condicional", "posicion")


# ---- prob_tp1 (primer_paso calibrado; no es dirección) ----
def test_prob_tp1_campo_y_none():
    from btcintel import primer_paso as pp
    if not pp.cargar():
        pytest.skip("sin tabla primer_paso")
    for hz in az.HORIZ_CALIBRADOS:
        assert hz in (15, 60, 240)
    assert az.horizonte_plan() == 60
    e = run(0.9, sigma_fn=lambda h: 0.003)["escenarios"][0]
    assert "prob_tp1" in e and "sigma_h" in e
    pt = e["prob_tp1"]
    assert pt is not None and 0 < pt["prob"] < 1 and pt["horizonte_min"] in (15, 60)
    assert az.desde_aqui(e, PX, 1)["prob_tp1"]["prob"] == pt["prob"]
    if True:
        assert set(pt) == {"prob", "horizonte_min", "n_hist", "calibracion_error_pp", "fuente", "aprox"}


def test_prob_tp1_none_sin_sigma_y_sin_romper():
    out = run(0.9)                                   # sin sigma_fn: campo ausente, resto intacto
    assert "prob_tp1" not in out and out["escenarios"][0]["rr1"] > 0
    out = run(0.9, sigma_fn=lambda h: None)
    assert out["prob_tp1"] is None and out["escenarios"][0]["prob_tp1"] is None
    out = run(0.9, sigma_fn=lambda h: 1 / 0)         # fallo del proveedor: se omite
    assert out["prob_tp1"] is None


def test_prob_tp1_recalcula_en_desde_aqui():
    out = run(0.9, sigma_fn=lambda h: 0.003)
    e = out["escenarios"][0]
    da = az.desde_aqui(e, PX)
    assert "prob_tp1" in da and "gana_tp1_pct" in da
    assert az.desde_aqui({**e, "sigma_h": None}, PX)["prob_tp1"] is None
    assert az.desde_aqui(e, e["tp1"] + 1)["prob_tp1"] is None      # ya pasó el objetivo


def test_prob_tp1_caduca_con_sigma_vieja():
    """La sigma se congela al crear el plan: pasado el horizonte no se muestra la prob. (auditoría)."""
    e = {"dir": 1, "tp1": 100_300.0, "tp2": 100_600.0, "stop": 99_800.0, "costo_pct": 0.01, "sigma_h": 0.003,
         "sigma_t": 1_000_000, "prob_tp1": {"horizonte_min": 60}}
    assert az.desde_aqui(e, PX, now_ms=1_000_000 + 61 * 60_000)["prob_tp1"] is None


# ---- guarda "cuchillo / impulso en contra" (docs/research/guarda_impulso.md) ----
import math  # noqa: E402

PISO = 49_464.0


def velas_caso(desde=50_400.0, hasta=49_200.0, n=1500, n_caida=90, ruido=15.0):
    """Captura del usuario: lateral ~50.400 y caída a cuchillo de 90 min (velas 5m rojas seguidas) hasta 49.200, perdiendo el piso 49.464."""
    t0 = 1_760_000_000_000 - 1_760_000_000_000 % 300_000
    c = [desde + ruido * math.sin(i / 7.0) for i in range(n - n_caida)]
    c += [desde + (hasta - desde) * (k + 1) / n_caida for k in range(n_caida)]
    o = [c[0]] + c[:-1]
    return {"t": [t0 + i * 60_000 for i in range(n)], "o": o, "h": [max(a, b) + 3 for a, b in zip(o, c)],
            "l": [min(a, b) - 3 for a, b in zip(o, c)], "c": c}, t0 + n * 60_000


def caso(sc, velas, now, px, **kw):
    return az.analizar(px, {"score": sc, "reasons": ["tendencia 1h alcista"]}, {"score": sc, "razones": []}, None, 60.0, COST,
                       extras_up=[(PISO, "nivel clave")], extras_dn=[(PISO, "nivel clave")], now_ms=now, velas=velas, **kw)


@pytest.mark.parametrize("sigma_fn", [None, lambda h: 0.004])
def test_caso_captura_cuchillo_no_long_a_mercado(sigma_fn):
    v, now = velas_caso()
    p = caso(0.6, v, now, 49_200.0, sigma_fn=sigma_fn)
    assert p["modo"] == "condicional" and p["dir"] == 0, "con caída fuerte y piso roto no hay entrada direccional"
    assert not any(e["dir"] > 0 and e["tipo"] in ("mercado", "límite") for e in p["escenarios"])
    g = p["guarda"]
    assert g["activa"] and g["lado_bloqueado"] == "LONG"
    assert any("cae con fuerza" in m for m in g["motivos"]) and any("rompió el piso $49,464" in m for m in g["motivos"])
    lg = next(e for e in p["escenarios"] if e["dir"] > 0)
    assert lg["trigger"] == PISO and "49,464" in lg["condicion"], "long solo si recupera el piso perdido con cierre 5m"
    assert "no compres todavía" in p["frase"] and p["frase"].startswith("Cae con fuerza")
    for e in p["escenarios"]:
        assert e["dir"] * (e["entry"] - e["stop"]) > 0 and e["rr1"] > 0
    assert p["impulso"]["z"][90] <= -az.IMP_K and p["impulso"]["roto_abajo"] == PISO


def test_espejo_subida_fuerte_no_short():
    v, now = velas_caso(desde=49_200.0, hasta=50_400.0)
    p = az.analizar(50_400.0, {"score": -0.6}, {"score": -0.6, "razones": []}, None, 60.0, COST,
                    extras_up=[(49_900.0, "nivel clave")], extras_dn=[(49_900.0, "nivel clave")], now_ms=now, velas=v,
                    sigma_fn=lambda h: 0.004)
    assert p["modo"] == "condicional" and p["guarda"]["lado_bloqueado"] == "SHORT" and "no vendas todavía" in p["frase"]
    sh = next(e for e in p["escenarios"] if e["dir"] < 0)
    assert sh["trigger"] == 49_900.0


def test_guarda_no_estorba_a_favor_ni_en_calma():
    v, now = velas_caso()
    p = caso(-0.6, v, now, 49_200.0, sigma_fn=lambda h: 0.004)        # SHORT a favor de la caída: sin guarda
    assert p["modo"] == "direccional" and p["dir"] == -1 and "guarda" not in p
    v2, now2 = velas_caso(hasta=50_390.0)                              # sin caída: LONG normal
    q = az.analizar(50_390.0, {"score": 0.6}, {"score": 0.6, "razones": []}, None, 60.0, COST, now_ms=now2, velas=v2,
                    sigma_fn=lambda h: 0.004)
    assert q["modo"] == "direccional" and q["dir"] == 1 and "guarda" not in q
    assert run(0.6)["modo"] == "direccional"                           # sin velas: comportamiento previo


def test_seguir_invalida_si_rompe_soporte_y_avisa():
    z = {"5m": [{**Z["5m"][0], "desde": 99_850.0, "hasta": 99_980.0}], "1m": []}
    p = run(0.5, z)                                                    # LONG a mercado apoyado en la zona 99.850-99.980
    e = p["escenarios"][0]
    assert e["tipo"] == "mercado" and e["soporte"] == 99_850.0 and e["stop"] < 99_850.0
    az.seguir(p, PX, close5=None, now_ms=2)
    assert p["vigente"] and p["aviso_estado"] is None
    az.seguir(p, 99_840.0, close5=99_845.0, now_ms=3)                 # cierre 5m bajo el soporte, aún sobre el stop
    assert p["estado"] == "invalidado" and not p["vigente"] and "decide sola" in p["aviso_estado"]
    q = run(0.5)
    az.seguir(q, q["escenarios"][0]["stop"] - 1, now_ms=2)
    assert q["estado"] == "stop" and not q["vigente"] and "stop" in q["aviso_estado"]


def test_seguir_caduca():
    p = run(0.0)
    az.seguir(p, PX, close5=PX, now_ms=1 + (az.CADUCA_MIN + 1) * 60_000)
    assert p["estado"] == "caducado" and not p["vigente"]


# ---- modo scalping (docs/research/scalping.md) ----
def zs(sop=(99_900.0, 99_980.0), res=(100_700.0, 100_800.0)):
    return {"5m": [{**Z["5m"][0], "desde": sop[0], "hasta": sop[1]}, {**Z["5m"][1], "desde": res[0], "hasta": res[1]}], "1m": []}


def test_scalp_por_defecto_niveles_y_costos():
    s = 0.006                                                         # sigma15 = 600 $ a 100k
    p = run(0.5, zs(), sigma_fn=lambda h: s if h == 15 else None)
    assert az.MODO_PLAN == "scalp" and p["modo_plan"] == "scalp" and p["vida_min"] == az.SCALP_VIDA_MIN == 30
    assert p["sigma15_fuente"] == "primer_paso" and abs(p["sigma15_pct"] - 0.6) < 1e-9
    e = p["escenarios"][0]
    sig = PX * s
    assert e["tipo"] == "mercado" and e["costo_pct"] == 0.12                # 0.06 %/lado aunque engine pase 10 bps
    far = 99_900.0 - az.SCALP_COLCHON_SIG * sig                             # detrás de la zona que justifica + colchón
    assert e["stop"] == round(PX - max(PX - far, az.SCALP_STOP_MIN_SIG * sig), 1) and "zona 5m" in e["stop_reason"]
    assert e["tp1"] == 100_700.0 and e["tp1"] - PX <= az.SCALP_TP_MAX_SIG * sig     # zona micro dentro del rango de 15 min
    cost = PX * 0.0012
    assert e["rr1"] == round((e["tp1"] - PX - cost) / (PX - e["stop"] + cost), 2) and e["rr1"] >= az.SCALP_RR_MIN
    assert not p["no_entres"] and "30 min" in p["frase"] and e["vale"] != "no"


def test_scalp_objetivo_al_borde_del_rango_si_la_zona_queda_lejos():
    s = 0.004
    e = run(0.5, zs(res=(102_000.0, 102_100.0)), sigma_fn=lambda h: s)["escenarios"][0]
    assert e["tp1"] == round(PX + az.SCALP_TP_MAX_SIG * PX * s, 1) and "rango esperado de 15 min" in e["tp_reasons"][0]


def test_scalp_no_entres_si_no_cubre_costos():
    p = run(0.5, zs(res=(100_250.0, 100_300.0)), sigma_fn=lambda h: 0.002)   # rango 15 min chico: obj. no paga 0.12 %
    assert p["no_entres"] and p["vale"] == "no" and p["frase"].startswith("NO ENTRES") and p["titular"].startswith("NO ENTRES")
    q = run(0.0, zs(res=(100_250.0, 100_300.0)), sigma_fn=lambda h: 0.002)   # condicional: también
    assert q["modo"] == "condicional" and q["no_entres"] == all(e["rr1"] < 1 for e in q["escenarios"])


def test_scalp_guarda_se_mantiene():
    v, now = velas_caso()
    p = caso(0.6, v, now, 49_200.0, sigma_fn=lambda h: 0.004)
    assert p["modo_plan"] == "scalp" and p["modo"] == "condicional" and p["guarda"]["lado_bloqueado"] == "LONG"
    assert p["frase"].startswith("Cae con fuerza")


def test_scalp_caduca_a_30_min_y_hora_no():
    p = run(0.5, zs(), sigma_fn=lambda h: 0.006)
    az.seguir(p, PX, now_ms=1 + 29 * 60_000)
    assert p["vigente"]
    az.seguir(p, PX, now_ms=1 + 31 * 60_000)
    assert p["estado"] == "caducado" and not p["vigente"] and "decide sola" in p["aviso_estado"]
    h = run(0.5, zs(), sigma_fn=lambda h: 0.006, modo_plan="hora")
    assert h["modo_plan"] == "hora" and h["vida_min"] == az.CADUCA_MIN and "historial_scalp" not in h
    az.seguir(h, PX, now_ms=1 + 31 * 60_000)
    assert h["vigente"] and h["estado"] == "abierto"


def test_scalp_feedback_expira_30_min(tmp_path):
    import sqlite3
    import numpy as np
    from btcintel import feedback as fb
    db = sqlite3.connect(tmp_path / "f.sqlite")
    fb.ensure(db)
    p = run(0.5, zs(), sigma_fn=lambda h: 0.006)
    p["id"] = p["t"] = 60_000
    assert fb.plan_guardar(db, p) == 1
    n = 300
    a = {"t": np.arange(n) * 60_000 + 120_000, "h": np.full(n, PX + 10), "l": np.full(n, PX - 10), "c": np.full(n, PX)}
    assert fb.plan_resolver(db, a, 60_000 + 40 * 60_000) == 1                   # a los 30 min ya expiró (no espera 4 h)
    r = db.execute("SELECT resultado, vida_min FROM fb_plan").fetchone()
    assert r == ("expiro", 30)


def test_scalp_historial_campos():
    p = run(0.5, zs(), sigma_fn=lambda h: 0.006)
    hs = p["historial_scalp"]
    assert hs is az.HISTORIAL_SCALP
    if hs is not None:
        assert {"toca_obj1_pct", "stop_pct", "caduca_pct", "exp_r_neta", "n", "periodo"} <= set(hs)
        assert abs(hs["toca_obj1_pct"] + hs["stop_pct"] + hs["caduca_pct"] - 100) < 0.6 and hs["n"] > 100


# ---- con posición abierta: guía para ESA posición (sin plan nuevo, sin montos en $) ----
Z1 = {"5m": [], "1m": [{"desde": 99_900.0, "hasta": 99_950.0, "tipo": "soporte", "fuerza": 0.5, "razones": ["VWAP"], "toques": 1, "roto": False},
                       {"desde": 100_400.0, "hasta": 100_450.0, "tipo": "resistencia", "fuerza": 0.5, "razones": ["H1"], "toques": 0, "roto": False}]}


def test_sin_posicion_dice_modo_plan_nuevo():
    p = run(0.5, zs(), sigma_fn=lambda h: 0.006)
    assert "Plan nuevo" in p["modo_titulo"] and p["modo"] in ("direccional", "condicional") and "guia" not in p


def test_posicion_long_mover_stop_y_tomar_ganancia():
    p = run(-0.8, Z1, sigma_fn=lambda h: 0.002, posicion={"side": 1, "entrada": 99_800.0, "stop": 99_500.0})
    g = p["guia"]
    assert p["modo"] == "posicion" and p["escenarios"] == [] and "LONG abierto" in p["modo_titulo"]
    assert g["accion"] == "mover_stop" and g["stop_nuevo"] == round(99_900.0 - az.SCALP_COLCHON_SIG * 200, 1)
    assert g["tomar_ganancia"] == 100_400.0 and g["tomar_ganancia"] - PX <= az.SCALP_TP_MAX_SIG * 200
    assert "Mueve el stop a 99,800" in p["frase"] and "Toma ganancia en 100,400" in p["frase"] and "$" not in p["frase"]
    assert az.seguir(p, PX + 50, now_ms=10**9) is p and p["modo"] == "posicion"          # seguir no la toca


def test_posicion_mantener_y_poner_stop():
    g = run(0.0, Z1, sigma_fn=lambda h: 0.002, posicion={"side": "LONG", "entrada": 99_800.0, "stop": 99_850.0})["guia"]
    assert g["accion"] == "mantener" and g["stop_nuevo"] is None
    g = run(0.0, Z1, sigma_fn=lambda h: 0.002, posicion={"side": -1, "entrada": 100_100.0, "stop": None})["guia"]
    assert g["lado"] == "SHORT" and g["accion"] == "poner_stop" and g["stop_nuevo"] == round(100_450.0 + az.SCALP_COLCHON_SIG * 200, 1)
    assert g["tomar_ganancia"] == round(PX - az.SCALP_TP_MAX_SIG * 200, 1)        # zona 1m a < 0.3σ15: se salta


def test_posicion_salir_ya_con_impulso_en_contra_y_cambio():
    v, now = velas_caso()
    p = caso(0.6, v, now, 49_200.0, sigma_fn=lambda h: 0.004, posicion={"side": 1, "entrada": 50_300.0, "stop": 48_000.0},
             cambio=[{"t": now - 5 * 60_000, "dir": "bajista", "texto": "posible giro"}, {"t": now - 2 * 60_000, "dir": 1}])
    g = p["guia"]
    assert g["accion"] == "salir" and "SAL YA" in p["frase"] and p["titular"].startswith("SAL YA")
    assert g["cambio_en_contra"]["hace_min"] == 5 and "posible cambio en contra" in p["frase"]
    q = caso(-0.6, v, now, 49_200.0, sigma_fn=lambda h: 0.004, posicion={"side": -1, "entrada": 50_300.0, "stop": 50_600.0})
    assert q["guia"]["accion"] != "salir" and q["guia"]["cambio_en_contra"] is None     # SHORT a favor de la caída


def test_plan_vigente_no_se_mueve_al_repulsar(monkeypatch):
    """Volver a pulsar Analizar con un plan vigente lo devuelve igual (los niveles no se mueven); forzar=True recalcula."""
    from types import SimpleNamespace
    from btcintel import engine as en
    monkeypatch.setattr(en.az, "seguir", lambda *a, **k: None)
    pb = {"disponible": True, "vigente": True, "modo": "direccional", "t": 1, "escenarios": [{"entry": 100.0}]}
    st = SimpleNamespace(price=100.5, plan_boton=pb, _posicion_abierta=lambda: None, _close5=lambda *a: None)
    r = en.Engine.analizar(st, 10, forzar=False)
    assert r is pb and r["mantenido"] is True and r["escenarios"][0]["entry"] == 100.0
    st2 = SimpleNamespace(price=100.5, plan_boton={**pb, "no_entres": True}, _posicion_abierta=lambda: None, _close5=lambda *a: None)
    with pytest.raises(AttributeError):          # NO ENTRES: no hay nada que mantener -> recalcula (aquí el stub no sabe)
        en.Engine.analizar(st2, 10, forzar=False)
