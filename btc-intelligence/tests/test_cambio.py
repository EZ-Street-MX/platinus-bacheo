import numpy as np

from btcintel import cambio as cb
from btcintel.research import cambio_bt as bt

T0 = 1_765_152_000_000          # lunes 2025-12-08 00:00 UTC


def _bars(c, v=None, wick=0.0):
    c = np.asarray(c, float)
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + wick
    l = np.minimum(o, c) - wick
    v = np.ones(len(c)) if v is None else np.asarray(v, float)
    return {"t": T0 + np.arange(len(c)) * 60_000, "o": o, "h": h, "l": l, "c": c, "v": v}


def test_sar_giro_techo_y_piso():
    c = np.r_[np.linspace(100, 120, 40), np.linspace(120, 100, 40)]
    b = _bars(c, wick=0.1)
    s = cb.sar_giros(b["h"], b["l"], b["c"])
    i_te = np.flatnonzero(s == cb.TECHO)
    assert len(i_te) and 40 <= i_te[0] <= 45          # gira poco después del máximo
    c2 = np.r_[np.linspace(120, 100, 40), np.linspace(100, 120, 40)]
    b2 = _bars(c2, wick=0.1)
    assert (cb.sar_giros(b2["h"], b2["l"], b2["c"]) == cb.PISO).any()


def test_rsi_extremos():
    r = cb.rsi(np.linspace(100, 130, 50))
    assert np.isnan(r[:14]).all() and r[-1] == 100.0
    r2 = cb.rsi(np.linspace(130, 100, 50))
    assert r2[-1] < 1


def test_pivotes_y_sin_futuro():
    h = np.array([1, 2, 3, 9, 3, 2, 1, 2, 3], float)
    l = h - 0.5
    ph, pl = cb.pivotes(h, l)
    assert list(ph) == [3]
    assert 6 not in pl          # el mínimo en 6 no tiene 3 velas posteriores: no confirmado


def test_mediana_prev_no_incluye_actual():
    x = np.r_[np.ones(60), 100.0]
    m = cb.mediana_prev(x)
    assert np.isnan(m[59]) and m[60] == 1.0


def test_niveles_semana():
    n = 8 * 1440
    t = T0 + np.arange(n) * 60_000
    h = np.r_[np.full(7 * 1440, 10.0), np.full(1440, 5.0)]
    h[100] = 50
    wh, wl, pwh, pwl = cb.niveles_semana(t, h, h - 1)
    assert np.isnan(wh[0]) and wh[101] == 50 and wh[100] == 10   # excluye la vela actual
    assert pwh[7 * 1440 + 10] == 50 and np.isnan(pwh[10])
    assert wh[7 * 1440 + 5] == 5                                   # semana nueva


def test_climax_y_mecha():
    c = np.r_[np.full(70, 100.0) + np.tile([0.0, 0.1], 35), 103.0]
    v = np.r_[np.ones(70), 10.0]
    b = _bars(c, v, wick=0.05)
    cl = cb.det_climax(b["o"], b["h"], b["l"], b["c"], b["v"])
    assert cl[-1] == cb.TECHO
    # mecha superior larga que toca un nivel en 101 y cierra debajo
    b["h"][-1], b["c"][-1], b["o"][-1], b["l"][-1] = 101.2, 100.0, 100.1, 99.9
    me = cb.det_mecha(b["o"], b["h"], b["l"], b["c"], b["v"], 0.002, [101.0])
    assert me[-1] == cb.TECHO


def test_conf_requiere_dos_tipos():
    a = np.zeros(10, np.int8); b = np.zeros(10, np.int8)
    a[3] = cb.TECHO; b[5] = cb.TECHO
    assert (cb.det_conf({"a": a, "b": b}) == cb.TECHO).sum() == 1
    b[5] = 0; b[8] = cb.TECHO
    assert not cb.det_conf({"a": a, "b": b}).any()      # a 5 velas: fuera de la ventana de 3


def test_marcas_respaldo_sin_ventaja():
    rng = np.random.default_rng(0)
    c = 100 * np.exp(np.cumsum(rng.standard_normal(600) * 0.002))
    b = _bars(c, rng.lognormal(0, 1, 600), wick=0.05)
    ms = cb.marcas(b, 0.004, validado={"mostrar": [], "etiquetas": {}}, max_velas=600)
    assert ms and all(m["tipo"] == "conf" and not m["medido"] for m in ms)
    assert all("sin ventaja comprobada" in m["texto"] and "$" not in m["texto"] for m in ms)
    assert {m["lado"] for m in ms} <= {"posible techo", "posible piso"}
    assert len(ms) <= 10 and [m["t"] for m in ms] == sorted(m["t"] for m in ms)


def test_validado_actual_es_coherente():
    v = cb.cargar_validado()
    assert v is not None and set(v["mostrar"]) <= set(cb.TIPOS)
    if not v["mostrar"]:
        assert v["etiquetas"]["conf"]["ventaja"] is False


def test_bt_paseo_aleatorio_sin_ventaja():
    rng = np.random.default_rng(1)
    n = 60_000
    c = 30000 * np.exp(np.cumsum(rng.standard_normal(n) * 0.0007))
    b = _bars(c, rng.lognormal(0, 0.8, n), wick=3.0)
    s = np.full(n, 0.0007 * np.sqrt(15))
    sigs = cb.detectar(b, s)
    Y, U, D, valid = bt.resultados(b, s)
    tp = bt.tendencia_previa(b["c"], s)
    r = bt.evaluar(b, sigs, Y, U, D, valid, s, tp, (100, n - 61), np.random.default_rng(2))
    assert abs(r["sar"]["giro_pct"] - 50) < 3 and abs(r["sar"]["dif_pp"]) < 3
    assert r["sar"]["neto_pct"] < 0                   # los costos dominan sin ventaja
