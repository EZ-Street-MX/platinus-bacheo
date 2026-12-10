import numpy as np

from btcintel import micro_levels as M

T0 = 20_000 * 86_400_000 + 14 * 3_600_000   # 14:00 UTC (sesion EE.UU.)


def _series(n=420, base=100_000.0, wob=60.0, seed=1):
    r = np.random.default_rng(seed)
    t = T0 + np.arange(n) * 60_000.0
    c = base + wob * np.sin(np.arange(n) / 9) + r.normal(0, 8, n)
    o = np.r_[c[0], c[:-1]]
    return {"t": t, "o": o, "h": np.maximum(o, c) + 10, "l": np.minimum(o, c) - 10, "c": c, "v": np.full(n, 5.0)}


def test_zonas_por_confluencia():
    a = _series(); now = int(a["t"][-1]) + 60_000
    z = M.compute_tf("5m", a, now, absorb=[{"precio": 99_900.0}], liqs=[])
    assert z and all(x["fuerza"] >= M.MIN_FUERZA and x["desde"] < x["hasta"] for x in z)
    assert sum(x["tipo"] == "soporte" for x in z) <= 3 and sum(x["tipo"] == "resistencia" for x in z) <= 3
    z2 = M.compute_tf("5m", a, now, absorb=[{"precio": 99_900.0}] * 1 + [{"precio": 99_905.0}], liqs=[])
    assert z2   # el 1000 redondo (100000) + absorcion cerca suma razones
    assert any(len(x["razones"]) >= 2 for x in z)


def test_sin_datos_sin_zonas():
    a = _series(30)
    assert M.compute_tf("1m", a, int(a["t"][-1]) + 60_000) == []


def test_roto_cambio_de_rol():
    a = _series(); now0 = int(a["t"][-1]) + 60_000
    sup = [x for x in M.compute_tf("5m", a, now0) if x["tipo"] == "soporte"]
    assert sup
    hasta, desde = sup[0]["hasta"], sup[0]["desde"]
    n = len(a["c"])
    # 12 velas: cierres por encima de la zona y luego caida con cierre 5m por debajo
    px = np.r_[np.full(20, hasta + 30), np.linspace(hasta + 30, desde - 80, 10)]
    t = a["t"][-1] + 60_000 * np.arange(1, len(px) + 1)
    b = {"t": np.r_[a["t"], t], "c": np.r_[a["c"], px]}
    b["o"] = np.r_[a["o"], np.r_[px[0], px[:-1]]]; b["h"] = np.r_[a["h"], np.maximum(b["o"][n:], px) + 2]
    b["l"] = np.r_[a["l"], np.minimum(b["o"][n:], px) - 2]; b["v"] = np.full(len(b["c"]), 5.0)
    now = int(b["t"][-1]) + 60_000
    z = M.compute_tf("5m", b, now)
    assert any(x["roto"] and x["tipo"] == "resistencia" for x in z)


def test_estable_hasta_cierre():
    a = _series(); tr = M.MicroTracker()
    now = (int(a["t"][-1]) + 60_000) // 300_000 * 300_000 + 300_000
    z1 = tr.update(a, now + 5_000)
    a2 = {k: v.copy() for k, v in a.items()}
    a2["c"][-1] += 40; a2["h"][-1] += 40     # ruido dentro de la misma vela 5m -> sin recalculo
    z2 = tr.update(a2, now + 60_000)
    assert z1["1m"] is z2["1m"] and z1["5m"] is z2["5m"]
    z3 = tr.update(a, now + 300_000)          # cierra otra vela 5m: se recalcula (con histeresis)
    assert z3["5m"] is not z1["5m"]


def test_hold_zones_histeresis():
    z = {"desde": 99_900.0, "hasta": 99_950.0, "tipo": "soporte", "fuerza": 0.5}
    tt: dict = {}
    held = M.hold_zones([], [z], 100_000.0, [], [], 0, tt)
    rival = {"desde": 99_930.0, "hasta": 99_990.0, "tipo": "soporte", "fuerza": 0.6}
    assert M.hold_zones(held, [rival], 100_000.0, [], [], 300_000, tt) == held          # 0.6 < 1.3 x 0.5
    fuerte = dict(rival, fuerza=0.7)
    assert M.hold_zones(held, [fuerte], 100_000.0, [], [], 600_000, tt) == [fuerte]    # >= +30 %
    assert M.hold_zones(held, [], 99_800.0, [], [], 900_000, dict(tt)) == []           # cierre 5m bajo la zona: rota
    tt2 = {(99_900.0, 99_950.0): 0}
    assert M.hold_zones(held, [], 100_000.0, [], [], 3_600_000, tt2) == []             # 60 min sin tocar y ausente
    tt3 = {(99_900.0, 99_950.0): 0}
    assert M.hold_zones(held, [], 100_000.0, [99_960.0], [99_940.0], 3_600_000, tt3) == held   # tocada: se mantiene


def test_causal():
    a = _series(); now = int(a["t"][-1]) + 60_000
    b = {k: np.r_[v, v[-1] + (5000 if k != "t" else 60_000)] for k, v in a.items()}
    assert M.compute_tf("5m", a, now) == M.compute_tf("5m", b, now)   # vela futura no cambia nada
