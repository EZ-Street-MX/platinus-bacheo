"""Flujo de órdenes (orderflow.py) y su uso en la decisión: datos construidos, sin red."""
import numpy as np
from btcintel import orderflow as of
from btcintel.decision import DecisionEngine
from test_decision import T0, direc, setup_for


def arrs(n=60, seed=1):
    rng = np.random.default_rng(seed)
    c = 100_000 + np.cumsum(rng.normal(0, 20, n))
    o = np.concatenate(([c[0]], c[:-1]))
    h, l = np.maximum(o, c) + 10, np.minimum(o, c) - 10
    v = rng.uniform(8, 12, n)
    bv = v * rng.uniform(0.45, 0.55, n)
    return {"t": np.arange(n) * 60_000.0, "o": o, "h": h, "l": l, "c": c, "v": v, "bv": bv}


def test_absorcion_compradora_detectada():
    a = arrs()
    a["v"][-1], a["bv"][-1] = 40.0, 6.0                 # volumen alto, 85 % vendedor agresivo
    a["h"][-1], a["l"][-1], a["o"][-1], a["c"][-1] = a["c"][-2] + 3, a["c"][-2] - 3, a["c"][-2], a["c"][-2] + 2   # rango chico, cierra arriba
    f = of.absorcion(a)
    assert f["lado"] == 1 and f["fuerza"] > 0.5 and f["precio"] is not None
    assert of.compute_tf(a)["zonas"][0]["tipo"] == "absorcion"


def test_absorcion_no_si_precio_cede_o_volumen_normal():
    a = arrs()
    a["bv"] = a["v"] / 2
    a["v"][-1], a["bv"][-1] = 40.0, 6.0
    a["h"][-1], a["l"][-1], a["o"][-1], a["c"][-1] = a["c"][-2] + 3, a["c"][-2] - 3, a["c"][-2] + 2, a["c"][-2] - 2   # cierra abajo
    assert of.absorcion(a)["lado"] == 0
    b = arrs()
    b["bv"] = b["v"] / 2                                 # delta nulo: nada que absorber
    assert of.absorcion(b)["lado"] == 0


def test_divergencia_bajista_y_alcista():
    a = arrs()
    n = len(a["c"])
    a["h"][-1] = a["h"][:-1].max() + 50
    a["v"][-1], a["bv"][-1] = 10.0, 1.0                  # nuevo máximo con delta muy negativo
    a["bv"][-5:-1] = a["v"][-5:-1] * 0.9
    f = of.divergencia(a)
    assert f["lado"] == -1 and f["tipo"] == "bajista"
    b = arrs()
    b["l"][-1] = b["l"][:-1].min() - 50
    b["bv"][-5:-1] = b["v"][-5:-1] * 0.1
    b["bv"][-1] = b["v"][-1] * 0.95
    assert of.divergencia(b)["lado"] == 1 and n == 60


def test_score_en_rango_y_liq_estimada_separada():
    a = arrs()
    mg = {"up": [{"price": 101_000, "usd": 9e6, "dist_pct": 1.0}], "down": [], "estimado": True}
    o = of.compute_tf(a, magnets=mg, aprox=True)
    assert -1 <= o["score"] <= 1 and o["real"] is False
    assert o["liq_est"]["real"] is False and o["liq_est"]["lado"] == 0 and "liq_est" not in o["features"]
    liq = [{"t": a["t"][-1], "side": "long", "price": 100_000, "usd": 1e6, "real": True}] * 3
    o2 = of.compute_tf(a, liq=liq, now_ms=int(a["t"][-1]) + 60_000)
    assert o2["features"]["liq_real"]["lado"] == -1 and o2["features"]["liq_real"]["real"] is True
    ag = of.agregar({"1m": o2})
    assert -1 <= ag["score"] <= 1


def test_flag_apagado_no_cambia_decision_y_encendido_veta():
    fl = {"score": -0.8, "razones": [{"texto": "Divergencia CVD bajista (5m)", "lado": -1, "fuerza": 0.8, "tf": "5m"}]}
    de0, de1, de2 = DecisionEngine(), DecisionEngine(), DecisionEngine()
    sg = lambda: setup_for(1, 100_000.0)  # noqa: E731
    v0 = de0.update(T0, 100_000.0, direc(1), {"action": "VIGILAR"}, sg)
    v1 = de1.update(T0, 100_000.0, direc(1), {"action": "VIGILAR"}, sg, flujo=fl, usar_flujo=False)
    v2 = de2.update(T0, 100_000.0, direc(1), {"action": "VIGILAR"}, sg, flujo=fl, usar_flujo=True)
    assert v0["accion"] == v1["accion"] == "LONG" and v1["setup"] == v0["setup"]
    assert v2["accion"] == "ESPERAR" and "Flujo" in v2["razones"][0]
    fa = {"score": 0.8, "razones": [{"texto": "Absorción compradora en 47,050 (5m)", "lado": 1, "fuerza": 0.8, "tf": "5m"}]}
    v3 = DecisionEngine().update(T0, 100_000.0, direc(1), {"action": "VIGILAR"}, sg, flujo=fa, usar_flujo=False)
    assert v3["accion"] == "LONG" and any("Absorción compradora" in r for r in v3["razones"])


def test_cargar_flag(tmp_path):
    p = tmp_path / "f.json"
    assert not of.cargar_flag(p)
    p.write_text('{"usar": true}')
    assert not of.cargar_flag(p)
    p.write_text('{"usar": true, "datos_reales": true}')
    assert of.cargar_flag(p)


def test_agregar_claves_planas_para_la_web():
    a = arrs()
    a["v"][-1], a["bv"][-1] = 40.0, 6.0
    a["h"][-1], a["l"][-1], a["o"][-1], a["c"][-1] = a["c"][-2] + 3, a["c"][-2] - 3, a["c"][-2], a["c"][-2] + 2
    ag = of.agregar({"5m": of.compute_tf(a, tf_ms=300_000)})
    assert ag["absorcion"][0]["lado"] == "compra" and ag["absorcion"][0]["precio"] and isinstance(ag["cvd_slope"], float)
    assert {"divergencia", "oi_delta", "delta", "score"} <= set(ag)
