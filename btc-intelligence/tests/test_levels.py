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
    e._ctx_levels = {"levels": [_lv(59_800, 0.7)]}; e._nk = None
    e.orderflow = None; e._ctx_mag = None; e.liqs = []; e.ctx = {}
    e.series = {60_000: type("S", (), {"arrays": lambda s: {"h": [], "l": []}})()}
    e._nivel_clave_tick(1_000_000, 60_000.0)
    first = e._nk
    e._ctx_levels = {"levels": [_lv(59_900, 0.95)]}
    e._nivel_clave_tick(1_000_000 + 60_000, 60_000.0)      # misma vela de 5m: no recalcula
    assert e._nk is first and e.ctx["nivel_clave"]["precio"] == 59_800
    e._nivel_clave_tick(1_200_000, 60_000.0)               # nueva vela 5m y rival >= +30 %: cambia
    assert e.ctx["nivel_clave"]["precio"] == 59_900


def _a1(t0, closes):
    c = np.asarray(closes, float)
    return {"t": t0 + np.arange(len(c)) * 60_000.0, "o": c, "h": c + 1, "l": c - 1, "c": c, "v": np.ones(len(c))}


def test_tracker_histeresis_rival_debil_no_cambia():
    tr = L.NivelClaveTracker()
    t0 = 300_000 * 1000
    a = _a1(t0 - 600_000, [60_000.0] * 10)
    r = tr.update([_lv(59_800, 0.7)], 60_000, t0, a)
    assert r["nivel_clave"]["precio"] == 59_800
    r = tr.update([_lv(59_800, 0.7), _lv(59_900, 0.85)], 60_000, t0 + 300_000, a)   # 0.85 < 1.3 x 0.7
    assert r["nivel_clave"]["precio"] == 59_800
    r = tr.update([_lv(59_800, 0.7), _lv(59_900, 0.85)], 60_050, t0 + 310_000, a)   # por tick: solo distancia
    assert r["nivel_clave"]["precio"] == 59_800 and r["nivel_clave"]["distancia_pct"] < -0.4


def test_tracker_ruptura_solo_con_cierre_5m_y_cambio_de_rol():
    tr = L.NivelClaveTracker()
    t0 = 300_000 * 1000
    lv = [_lv(59_800, 0.7), _lv(60_300, 0.6)]
    tr.update(lv, 60_000, t0, _a1(t0 - 600_000, [60_000.0] * 10))
    r = tr.update(lv, 59_700, t0 + 30_000, _a1(t0 - 600_000, [60_000.0] * 10))     # tick bajo el nivel: NO roto
    assert r["soporte"]["precio"] == 59_800 and not r["soporte"]["roto"]
    a = _a1(t0 - 600_000, [60_000.0] * 10 + [59_700.0] * 5)                           # cierre 5m bajo el soporte
    r = tr.update(lv, 59_700, t0 + 300_000, a)
    k = r["nivel_clave"]
    assert k["precio"] == 59_800 and k["roto"] and k["tipo"] == "resistencia" and k["tipo_orig"] == "soporte"
    assert "soporte perdido, ahora resistencia" in k["texto"]
    assert r["resistencia"]["precio"] == 60_300            # la resistencia mostrada no se desplaza (histéresis)
    assert r["soporte"] is None or r["soporte"]["precio"] != 59_800


def test_tracker_expira_tras_60_min_sin_tocar():
    tr = L.NivelClaveTracker()
    t0 = 300_000 * 1000
    a = _a1(t0 - 600_000, [60_000.0] * 10)
    tr.update([_lv(59_500, 0.7)], 60_000, t0, a)
    lv = [_lv(59_500, 0.7), _lv(59_800, 0.75)]
    for k in range(1, 12):                                                           # 55 min: se mantiene
        assert tr.update(lv, 60_000, t0 + k * 300_000, a)["soporte"]["precio"] == 59_500
    assert tr.update(lv, 60_000, t0 + 12 * 300_000, a)["soporte"]["precio"] == 59_800  # 60 min sin tocar


def test_estadistica_solo_si_validado(monkeypatch):
    lv = [{"price": 59_800.0, "kind": "high", "strength": 0.6, "label": "Máx semana"}]
    monkeypatch.setattr(L, "NK_STATS", {})
    k = L.nivel_clave(lv, 60_000, 0)["nivel_clave"]
    assert "estadistica" not in k and k["fuerza"] == 0.6
    st = {"propiedad": "continuación", "texto": "sigue 1.20× más", "n": 416, "ic": [1.08, 1.34], "peso": 0.15}
    monkeypatch.setattr(L, "NK_STATS", {"max_min_semana": st})
    k = L.nivel_clave(lv, 60_000, 0)["nivel_clave"]
    assert k["estadistica"]["texto"] == "sigue 1.20× más" and k["estadistica"]["n"] == 416 and k["fuerza"] == 0.75
    assert L.nk_tipo("Máx día ant", "high") == "max_min_dia_ant" and L.nk_tipo("Apertura semana", "open") == "apertura_semana"
    assert L.nk_tipo("VWAP día", "vwap") is None
