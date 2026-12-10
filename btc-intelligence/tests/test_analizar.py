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
        assert p["disponible"] and p["escenarios"] and p["modo"] in ("direccional", "condicional")
        for e in p["escenarios"]:
            assert e["dir"] * (e["entry"] - e["stop"]) > 0 and e["dir"] * (e["tp1"] - e["entry"]) > 0 and e["rr1"] > 0
        assert p.get("prob") is None                            # sim: rangecast no aplica (no hay validación real)
        assert c.get("/api/snapshot").json()["analisis"]["id"] == p["id"]    # queda fijo en el snapshot
        assert c.post("/api/analizar").json()["modo"] in ("direccional", "condicional")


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
    assert p["estado"] == "invalidado" and not p["vigente"] and "Analizar" in p["aviso_estado"]
    q = run(0.5)
    az.seguir(q, q["escenarios"][0]["stop"] - 1, now_ms=2)
    assert q["estado"] == "stop" and not q["vigente"] and "stop" in q["aviso_estado"]


def test_seguir_caduca():
    p = run(0.0)
    az.seguir(p, PX, close5=PX, now_ms=1 + (az.CADUCA_MIN + 1) * 60_000)
    assert p["estado"] == "caducado" and not p["vigente"]
