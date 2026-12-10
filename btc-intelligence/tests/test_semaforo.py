import numpy as np
from btcintel import semaforo as sm
from btcintel.ml.corto import feats_B


def _bars(n=1700, seed=1):
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.0005, n)))
    t = (np.arange(n) * 60_000 + 1_700_000_000_000).astype("int64")
    v = rng.uniform(1, 5, n)
    return {"t": t.astype(float), "o": c, "h": c * 1.0003, "l": c * 0.9997, "c": c, "v": v, "bv": v * 0.5}


def test_features_causales():
    a = _bars()
    X1, _ = feats_B(a)
    b = {k: v.copy() for k, v in a.items()}
    for k in ("o", "h", "l", "c", "v", "bv"):
        b[k][1600:] *= 1.5                      # cambia solo el futuro
    X2, _ = feats_B(b)
    assert np.allclose(X1[:1600], X2[:1600], equal_nan=True)


def test_cortes():
    assert sm.color(0.85) == "verde" and sm.color(0.8) == "verde"
    assert sm.color(0.6) == "ambar" and sm.color(0.5) == "ambar" and sm.color(0.49) == "rojo"


def test_carga_y_calculo():
    cfg = sm.cargar()
    assert cfg and "BTCUSDT" in cfg["simbolos"]
    a = _bars()
    now = int(a["t"][-1]) + 30_000                # la última vela está en curso
    r = sm.calcular(a, cfg, "BTCUSDT", now)
    assert r and r["color"] in ("verde", "ambar", "rojo") and 0 <= r["prob"] <= 1 and r["rango_esp_pct"] > 0
    assert r["t"] == int(a["t"][-1])              # usa hasta la vela cerrada anterior
    assert sm.calcular({k: v[:500] for k, v in a.items()}, cfg, "BTCUSDT", now) is None
    assert sm.calcular(a, None, "BTCUSDT", now) is None
