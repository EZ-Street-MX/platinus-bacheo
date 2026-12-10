import json

import numpy as np
from btcintel.setup import (
    M15_MS,
    PREC_DEF,
    _ajusta_stop,
    build_setup_fijo,
    cargar_precision,
    evaluate_row,
    plan,
)

P = dict(PREC_DEF)


def _z(lo, hi):
    return {"price": lo, "label": "zona de demanda 1h", "strength": 0.4, "src": "zone", "side": "L", "tf": "1h", "lo": lo, "hi": hi, "t": 0}


def _h(p, s=0.6, label="máximo de 4h", src="swing"):
    return {"price": p, "label": label, "strength": s, "src": src, "side": "H", "tf": "4h"}


def test_flag_file(tmp_path):
    f = tmp_path / "p.json"
    assert cargar_precision(f) is None
    f.write_text(json.dumps({"usar": True}))
    assert cargar_precision(f) is None
    f.write_text(json.dumps({"usar": True, "datos_reales": True, "k_atr15": 2.0}))
    assert cargar_precision(f)["k_atr15"] == 2.0


def test_stop_floor_atr15_and_wick():
    s, n = _ajusta_stop(46_990.0, 1, 47_000.0, [], 100.0, 0.0, P)       # 10 de distancia < 1.5 x 100
    assert s <= 47_000 - 150 and "ruido" in n
    s2, _ = _ajusta_stop(46_900.0, 1, 47_000.0, [], 10.0, 300.0, P)     # mecha típica 300
    assert s2 <= 46_700
    s3, _ = _ajusta_stop(46_000.0, 1, 47_000.0, [], 10.0, 0.0, P)       # ya fuera del ruido: no se acerca
    assert s3 <= 46_000 and s3 > 45_900


def test_stop_beyond_liq_cluster_and_round_number():
    liq = {"price": 46_500.0, "src": "liq", "side": None, "label": "liq", "strength": 0.5}
    s, n = _ajusta_stop(46_520.0, 1, 47_000.0, [liq], 1.0, 0.0, P)
    assert s < 46_500 and "liquidaciones" in n
    s, n = _ajusta_stop(46_000.0, 1, 47_000.0, [], 1.0, 0.0, P)         # justo en 46,000
    assert s < 46_000 and "redondo" in n
    s, _ = _ajusta_stop(48_010.0, -1, 47_000.0, [], 1.0, 0.0, P)        # SHORT: buffer hacia arriba
    assert s > 48_000


def test_target_frontrun_and_net_rr():
    lv = [_z(46_850, 46_950), _h(47_900.0)]
    e = plan("p", 1, 47_000.0, lv, 100.0, prec=P, atr15=10.0)
    assert e["operable"] and e["tp1"] < 47_900 and abs(e["tp1"] - 47_900 * (1 - 0.0007)) < 40
    assert "47,900" in e["tp_reasons"][0] and e["rr1_neto"] < e["rr1"] and e["precision"]
    assert e["tp1"] > e["entry"] and e["stop"] < e["entry"]


def test_wall_before_target_clips_or_blocks():
    lv = [_z(46_850, 46_950), _h(47_450.0, 0.7, "máximo de 1d"), _h(48_300.0, 1.0)]
    e = plan("p", 1, 47_000.0, lv, 100.0, prec=P, atr15=10.0)
    assert (not e["operable"]) or e["tp1"] < 47_450
    assert plan("p", 1, 47_000.0, lv, 100.0)["tp1"] >= 47_450            # sin flag: comportamiento clásico
    muro = [_z(46_850, 46_950), _h(47_150.0, 0.8, "máximo de 1d"), _h(48_300.0, 1.0)]
    b = plan("p", 1, 47_000.0, muro, 100.0, prec=P, atr15=10.0)
    assert not b["operable"] and "nivel fuerte" in b["motivo"]
    assert plan("p", 1, 47_000.0, muro, 100.0)["tp1"] > 47_150


def test_mid_range_limit_entry_with_expiry():
    lv = [_z(46_850, 46_950), _h(47_900.0),
          {"price": 46_000.0, "label": "mínimo de 4h", "strength": 0.6, "src": "swing", "side": "L", "tf": "4h"},
          {"price": 48_000.0, "label": "máximo de 1h", "strength": 0.6, "src": "swing", "side": "H", "tf": "1h"}]
    # precio 47,000: (47000-46000)/(48000-46000) = 0.5 => a mitad de rango
    e = plan("p", 1, 47_000.0, lv, 100.0, prec=P, atr15=10.0)
    assert e["tipo"] == "retroceso" and e["entry"] == 46_950.0 and e["entrada_expira_ms"] == 4 * M15_MS and "4 velas" in e["condicion"]
    assert plan("p", 1, 47_000.0, lv, 100.0)["tipo"] == "ahora"          # sin flag
    row = {"t": 0, "dir": 1, "tipo": "retroceso", "trigger": 46_950.0, "stop": 46_000.0, "tp1": 47_900.0, "tp2": None,
           "entrada_expira_ms": 4 * M15_MS}
    bars = {"t": np.arange(10) * M15_MS, "h": np.full(10, 47_300.0), "l": np.r_[np.full(6, 47_100.0), 46_900.0, np.full(3, 47_100.0)]}
    assert evaluate_row(row, bars, 5 * M15_MS)["result"] == "sin_entrada"   # tocó el borde en la vela 6, tras expirar


def test_bugs_nan_empty_levels():
    assert not plan("p", 1, 47_000.0, [], 100.0)["operable"]
    assert not plan("p", 1, 47_000.0, [_h(48_000)], float("nan"))["operable"]
    assert not plan("p", -1, float("nan"), [], 100.0)["operable"]
    for d, lv in ((1, [_h(float("nan"))]), (-1, [])):
        e = plan("p", d, 47_000.0, lv, 100.0)
        assert not e["operable"] or d * (e["tp1"] - e["entry"]) > 0 and d * (e["entry"] - e["stop"]) > 0


def test_setup_stable_until_15m_close():
    calls = []

    def fake(direction, series, price, now_ms, *a, **k):
        calls.append(price)
        return {"disponible": True, "price": price, "escenarios": [
            {"operable": True, "tipo": "ahora", "dir": 1, "stop": 46_000.0, "tp1": 48_000.0, "tp2": None}]}
    import btcintel.setup as s
    old, s.build_setup = s.build_setup, fake
    try:
        c, d, t0 = {}, {"dir": "LONG"}, 10 * M15_MS
        a = build_setup_fijo(c, d, {}, 47_000.0, t0 + 1000)
        b = build_setup_fijo(c, d, {}, 47_100.0, t0 + 600_000)
        assert len(calls) == 1 and b["escenarios"] == a["escenarios"] and b["price"] == 47_100.0
        build_setup_fijo(c, d, {}, 47_100.0, t0 + M15_MS + 1)            # nuevo cierre
        assert len(calls) == 2
        build_setup_fijo(c, d, {}, 45_900.0, t0 + M15_MS + 2)            # stop cruzado: invalida
        assert len(calls) == 3
        build_setup_fijo(c, {"dir": "SHORT"}, {}, 45_900.0, t0 + M15_MS + 3)
        assert len(calls) == 4
    finally:
        s.build_setup = old
