"""Coherencia entre etiqueta/razones, plan congelado, vigencia del setup y nivel clave (datos SINTÉTICOS: solo lógica)."""
import btcintel.signals as sg
from btcintel import analizar as az
from btcintel import levels as L
from btcintel import setup as stp
from btcintel.bars import bars_to_arrays
from btcintel.features import Evidence, compute
from btcintel.signals import build_signal
from test_core import rw_bars


def _sig(evs, monkeypatch):
    f = compute(bars_to_arrays(rw_bars(400)))
    monkeypatch.setattr(sg, "bar_evidence", lambda f, i: evs)
    return build_signal("5m", f, [], None, {})


def test_senal_mixta_es_neutral_y_separa_lados(monkeypatch):
    evs = [Evidence("a", 1, 1.0, "anticipa", "Absorción compradora", 2.0),
           Evidence("tendencia", -1, 1.0, "confirma", "Tendencia bajista en EMA 9/21", 1.0),
           Evidence("ruptura", -1, 0.5, "confirma", "Ruptura de soporte 100", 1.0)]
    s = _sig(evs, monkeypatch)
    assert s["bias"] == "neutral" and s["mixta"] and s["phase"] == "neutral"
    assert {e["dir"] for e in s["pro"]} == {1} and {e["dir"] for e in s["contra"]} == {-1}
    assert "mixtas" in s["explanation"] and "bajista" in s["explanation"]


def test_senal_clara_razones_del_lado_de_la_etiqueta(monkeypatch):
    evs = [Evidence("a", 1, 1.0, "anticipa", "Absorción compradora", 1.5),
           Evidence("b", 1, 1.0, "confirma", "Ruptura de resistencia", 1.2),
           Evidence("tendencia", -1, 0.25, "confirma", "Tendencia bajista", 0.8)]
    s = _sig(evs, monkeypatch)
    assert s["bias"] == "alcista" and not s["mixta"]
    assert all(e["dir"] == 1 for e in s["pro"]) and all(e["dir"] == -1 for e in s["contra"])


def _plan(d=1):
    zonas = {"5m": [{"desde": 99_700.0, "hasta": 99_800.0, "tipo": "soporte", "fuerza": 0.6, "razones": ["x"], "roto": False}]}
    return az.analizar(100_000.0, {"score": 0.5 * d, "reasons": []}, {"score": 0.5 * d, "razones": []}, zonas, 100.0, 10.0, now_ms=1)


def test_plan_congela_vale_y_muestra_desde_aqui():
    p = _plan()
    vale0, rr0 = p["vale"], p["escenarios"][0]["rr1"]
    e = p["escenarios"][0]
    az.seguir(p, e["entry"] + 0.8 * e["riesgo"], None, 2)           # precio se movió a favor
    assert p["vale"] == vale0 and p["escenarios"][0]["rr1"] == rr0 and p["vale_congelado"]
    da = p["escenarios"][0]["desde_aqui"]
    assert da["gana_tp1_pct"] > 0 and da["pierde_stop_pct"] > 0
    assert da["rr1_actual"] != rr0


def test_desde_aqui_precio_pasado_el_objetivo():
    e = _plan()["escenarios"][0]
    da = az.desde_aqui(e, e["tp1"] + 10)
    assert da["gana_tp1_pct"] < 0 and da["vale_actual"] == "no"


def _setup(price_dir=1, tipo="ahora"):
    return {"disponible": True, "price": 99_242.0, "texto": "COMPRAR ahora cerca de $99,242", "escenarios": [
        {"id": "principal", "operable": True, "tipo": tipo, "dir": price_dir, "dir_name": "LONG" if price_dir > 0 else "SHORT",
         "entry": 99_242.0, "stop": 98_742.0, "tp1": 100_000.0, "tp2": None}]}


def test_setup_caduca_si_precio_se_aleja():
    vig = stp.anotar_vigencia(_setup(), 99_200.0, 123)
    assert vig["estado"] == "vigente" and vig["creado_ms"] == 123 and vig["conflicto_con_analizar"] is False
    cad = stp.anotar_vigencia(_setup(), 98_837.0, 123)            # 405 > 0.5 x 500
    assert cad["estado"] == "caducado" and cad["texto"].startswith("CADUCADO")
    assert stp.anotar_vigencia(_setup(), 98_700.0, 123)["estado"] == "caducado"            # cruzó el stop
    assert stp.anotar_vigencia(_setup(tipo="retroceso"), 98_837.0, 1)["estado"] == "vigente"


def test_setup_conflicto_con_analizar():
    plan_corto = {"disponible": True, "modo": "direccional", "dir": -1, "dir_name": "SHORT"}
    r = stp.anotar_vigencia(_setup(), 99_200.0, 1, plan_corto)
    assert r["conflicto_con_analizar"] is True and "Analizar" in r["texto"]
    mismo = stp.anotar_vigencia(_setup(), 99_200.0, 1, {**plan_corto, "dir": 1})
    assert mismo["conflicto_con_analizar"] is False


def test_nivel_clave_roto_texto_y_dentro_de_zona():
    r = L.nivel_clave([{"price": 59_800.0, "strength": 0.7, "kind": "poc", "label": "POC"}], 60_000, 0)
    k = L.nivel_clave_tick(r, 59_700.0)["nivel_clave"]
    assert k["roto"] and k["tipo"] == "resistencia" and "soporte perdido, ahora resistencia" in k["texto"]
    k = L.nivel_clave_tick(r, 59_790.0)["nivel_clave"]                    # a 0.017 %: dentro de la zona
    assert k["dentro_zona"] and not k["roto"] and k["texto"] == "dentro de la zona"
