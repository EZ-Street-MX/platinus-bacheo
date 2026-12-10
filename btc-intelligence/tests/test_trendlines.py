"""trendlines: canal sintético (SOLO prueba de código; no es evidencia real), estabilidad con histéresis y ruptura."""
import math

import numpy as np

from btcintel import trendlines as tl

TF = 300_000
SIG = 0.002


def canal(n=300, pend=0.0002, ancho=0.006, periodo=24, ruido=0.0, seed=0, t0=1_700_000_000_000):
    """Precio log que oscila entre dos rectas paralelas (pendiente por vela)."""
    rng = np.random.default_rng(seed)
    i = np.arange(n)
    base = math.log(50_000) + pend * i
    osc = 0.5 * ancho * (1 + np.sin(2 * np.pi * i / periodo))   # 0..ancho
    lc = base + osc + ruido * rng.standard_normal(n)
    c = np.exp(lc)
    h = c * np.exp(0.0004)
    l = c * np.exp(-0.0004)
    t = t0 + TF * i
    return t, h, l, c


def test_pivotes_basicos():
    h = np.array([1, 2, 3, 2, 1, 2, 5, 2, 1.0])
    l = h - 0.5
    ih, il = tl.pivotes(h, l, k=2)
    assert list(ih) == [2, 6] and list(il) == [4]


def test_canal_alcista_sintetico():
    t, h, l, c = canal()
    out = tl.linea_dominante(t, h, l, c, SIG)
    assert out is not None
    assert out["tipo"] == "alcista" and out["toques"] >= 3 and not out["roto"]
    assert abs(out["pendiente_pct_h"] - (math.exp(0.0002 * 12) - 1) * 100) < 0.05
    assert out["canal"] is not None and out["canal"]["sup"]["p2"]["precio"] > out["canal"]["inf"]["p2"]["precio"]
    assert out["p1"]["t"] < out["p2"]["t"] == int(t[-1])


def test_lateral_y_bajista():
    t, h, l, c = canal(pend=0.0)
    assert tl.linea_dominante(t, h, l, c, SIG)["tipo"] == "lateral"
    t, h, l, c = canal(pend=-0.0002)
    assert tl.linea_dominante(t, h, l, c, SIG)["tipo"] == "bajista"


def test_estable_y_solo_al_cierre():
    t, h, l, c = canal(n=600, ruido=0.0003, seed=3)
    tr = tl.TrendTracker()
    ids = []
    for i in range(300, 600):
        out = tr.update(t[:i], h[:i], l[:i], c[:i], SIG)
        assert tr.update(t[:i], h[:i], l[:i], c[:i], SIG) is out       # misma vela: no recalcula
        ids.append(out["id"] if out else None)
    horas = 300 / 12
    assert len(tr.cambios) / horas <= 1.0
    assert ids[-1] is not None


def test_ruptura_reemplaza_o_marca_roto():
    t, h, l, c = canal(n=300)
    tr = tl.TrendTracker()
    for i in range(200, 301):
        tr.update(t[:i], h[:i], l[:i], c[:i], SIG)
    antes = tr.out
    assert antes is not None and not antes["roto"]
    lado = 1 if antes["lado"] == "soporte" else -1
    # cierre 5m muy del lado contrario (> 0.5 sigma15)
    v = math.log(antes["p2"]["precio"]) + 0.0002 - lado * 3 * SIG
    t2 = np.r_[t, t[-1] + TF]
    c2 = np.r_[c, math.exp(v)]
    h2 = np.r_[h, max(c[-1], c2[-1]) * 1.0004]
    l2 = np.r_[l, min(c[-1], c2[-1]) * 0.9996]
    out = tr.update(t2, h2, l2, c2, SIG)
    assert out is None or out["roto"] or out["id"] != antes["id"]
    assert tr.cur is None or tr.cur["roto"] or tr.cambios


def test_sin_sigma_usa_aproximada():
    t, h, l, c = canal(ruido=0.0003)
    out = tl.TrendTracker().update(t, h, l, c, None)
    assert out is None or out["sigma_fuente"] == "aprox"


def test_estadistica_sin_validacion_es_guia_visual(tmp_path):
    f = tmp_path / "v.json"
    f.write_text('{"validadas": {}, "nota": "guía visual, sin ventaja comprobada"}')
    e = tl.estadistica(f)
    assert e["validada"] is False and e["texto"] == "guía visual, sin ventaja comprobada"
    assert tl.estadistica(tmp_path / "no.json")["texto"] == "guía visual, sin ventaja comprobada"
