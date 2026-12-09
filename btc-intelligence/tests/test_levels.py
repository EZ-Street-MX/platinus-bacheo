import numpy as np

from btcintel import levels as L

H = 3_600_000
D0 = 20_000 * L.DAY_MS  # 2024-10-04 (viernes) 00:00 UTC aprox.


def _bars(n, start=D0, price=60_000.0, vol=1.0):
    t = start + np.arange(n) * L.MIN_MS
    c = np.full(n, price)
    return {"t": t.astype(float), "o": c.copy(), "h": c + 5, "l": c - 5, "c": c.copy(), "v": np.full(n, vol)}


def test_poc_vah_val():
    # volumen concentrado cerca de 100: POC ahí
    h = np.array([105, 101, 101, 140.0]); l = np.array([95, 99, 99, 130.0]); v = np.array([1, 50, 50, 1.0])
    pr = L.volume_profile(h, l, v, tick=1.0)
    assert 99 <= pr["poc"] <= 101
    assert pr["val"] <= 99 and 101 <= pr["vah"] < 130


def test_profile_trades():
    pr = L.volume_profile_trades([100.2, 100.4, 100.6, 110.0], [5, 5, 5, 1], tick=1.0)
    assert 100 <= pr["poc"] <= 101


def test_causal():
    a = _bars(600)
    a["c"] += np.sin(np.arange(600)) * 20; a["h"] = a["c"] + 5; a["l"] = a["c"] - 5
    now = int(a["t"][399] + L.MIN_MS)
    k1 = L.key_levels({k: v[:400] for k, v in a.items()}, now)
    k2 = L.key_levels(a, now)  # con futuro
    assert k1 == k2


def test_session_funding_weekend():
    assert L.session_of(D0 + 3 * H) == "Asia"
    assert L.session_of(D0 + 9 * H) == "Europa"
    assert L.session_of(D0 + 15 * H) == "EE.UU."
    assert L.session_of(D0 + 22 * H) == "Asia"
    assert L.next_funding_min(D0 + 7 * H + 30 * L.MIN_MS) == 30
    assert L.next_funding_min(D0 + 23 * H) == 60
    assert L.next_funding_min(D0 + 8 * H) == 0
    # 1970-01-05 lunes; D0 = día 20000 -> jueves+20000 d
    assert L.is_weekend(5 * L.DAY_MS) is False and L.is_weekend(2 * L.DAY_MS) is True  # 3-ene-1970 sábado


def test_reference_levels_and_confluence():
    a = _bars(2 * 1440 + 600, start=D0)
    now = int(a["t"][-1] + L.MIN_MS)
    kl = L.key_levels(a, now)
    kinds = {x["kind"] for x in kl["levels"]}
    assert {"open", "high", "low", "poc", "vah", "val", "vwap", "round"} <= kinds
    assert any(x["label"] == "Apertura día ant" for x in kl["levels"])
    assert any(x["price"] == 60_000 and x["kind"] == "round" for x in kl["levels"])
    # POC/VWAP/aperturas (60000) coinciden con el redondo -> fuerza alta
    r = [x for x in kl["levels"] if x["kind"] == "round" and x["price"] == 60_000][0]
    assert r["confluence"] >= 2 and r["strength"] > 0.5
    lone = [x for x in kl["levels"] if x["kind"] == "round" and x["price"] == 61_500][0]
    assert lone["strength"] < r["strength"]


def test_nearest_and_evidence():
    lv = {"levels": [{"price": 59_000, "kind": "low", "strength": .4, "label": "a"},
                     {"price": 60_020, "kind": "high", "strength": .4, "label": "b"},
                     {"price": 61_000, "kind": "round", "strength": .3, "label": "c"}]}
    assert L.nearest(lv, 60_000, "above")["price"] == 61_000  # 60020 dentro del margen
    assert L.nearest(lv, 60_000, "above", margin_pct=0)["price"] == 60_020
    assert L.nearest(lv, 60_000, "below")["price"] == 59_000
    assert L.nearest(lv, 62_000, "above") is None
    a = _bars(5)
    kl = {"levels": [{"price": 60_003, "kind": "vah", "strength": .4, "label": "VAH día"}]}
    ev = L.context_evidence(kl, a)
    assert ev and all(e.weight == 0 and e.kind == "contexto" for e in ev)


def _lv(p, s=0.6, kind="poc"):
    return {"price": p, "kind": kind, "strength": s, "label": f"{kind} {p}"}


def test_nivel_clave_elige_mas_fuerte_y_razones_reales():
    lv = [_lv(59_800, 0.55, "poc"), _lv(59_500, 0.7, "low"), _lv(60_300, 0.6, "vah")]
    r = L.nivel_clave(lv, 60_000, 0, liqs=[{"price": 59_800, "usd": 1e6}])
    k = r["nivel_clave"]
    assert k["precio"] == 59_800 and k["tipo"] == "soporte"      # 0.55+0.2 > 0.7
    assert "liquidaciones reales" in k["razones"] and "POC" in k["razones"]
    assert r["resistencia"]["precio"] == 60_300


def test_nivel_clave_null_sin_fuerza():
    r = L.nivel_clave([_lv(59_900, 0.3, "round")], 60_000, 0)
    assert r["nivel_clave"] is None and r["soporte"] is None


def test_nivel_clave_roto_cambia_rol():
    r = L.nivel_clave([_lv(59_800, 0.7)], 60_000, 0)
    t = L.nivel_clave_tick(r, 59_700)
    assert t["nivel_clave"]["roto"] and t["nivel_clave"]["tipo"] == "resistencia"
    assert L.nivel_clave_tick(r, 59_900)["nivel_clave"]["roto"] is False


def test_nivel_clave_estable_en_engine():
    from btcintel.engine import Engine
    e = Engine.__new__(Engine)
    e._ctx_levels = {"levels": [_lv(59_800, 0.7)]}; e._nk = None; e._nk_bar = -1
    e.orderflow = None; e._ctx_mag = None; e.liqs = []; e.ctx = {}
    e.series = {60_000: type("S", (), {"arrays": lambda s: {"h": [], "l": []}})()}
    e._nivel_clave_tick(1_000_000, 60_000.0)
    first = e._nk
    e._ctx_levels = {"levels": [_lv(59_900, 0.9)]}
    e._nivel_clave_tick(1_000_000 + 60_000, 60_000.0)      # misma vela de 15m: no recalcula
    assert e._nk is first and e.ctx["nivel_clave"]["precio"] == 59_800
    e._nivel_clave_tick(1_000_000 + 900_000, 60_000.0)     # nueva vela: recalcula
    assert e.ctx["nivel_clave"]["precio"] == 59_900
