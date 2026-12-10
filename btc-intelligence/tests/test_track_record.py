# ruff: noqa: E501
import sqlite3

import numpy as np
from btcintel import journal as J

T0 = 1_700_000_000_000
M = 60_000


def bars(rows):
    t = np.array([T0 + i * M for i in range(len(rows))], float)
    return {"t": t, "h": np.array([r[0] for r in rows], float), "l": np.array([r[1] for r in rows], float),
            "c": np.array([r[2] for r in rows], float)}


def row(d=1, tp2=130.0):
    return {"dir": d, "entry": 100.0, "stop": 90.0, "tp1": 115.0, "tp2": tp2, "desde_ms": T0}


def test_stop_and_both_same_bar():
    r = J.dec_resolve_row(row(), bars([(101, 95, 98), (120, 85, 100)]), T0 + 10 * M)
    assert r["result"] == "stop" and r["r"] == -1.0 and r["mae_r"] == 1.5


def test_tp2_and_tp1_then_stop():
    r = J.dec_resolve_row(row(), bars([(116, 99, 110), (131, 110, 125)]), T0 + 10 * M)
    assert r["result"] == "tp2" and r["r"] == 3.0 and r["tp1_t"] == T0
    r = J.dec_resolve_row(row(), bars([(116, 99, 110), (112, 89, 90)]), T0 + 10 * M)
    assert r["result"] == "tp1" and r["r"] == 1.5


def test_short_open_and_expiry():
    s = row(-1)
    s.update(stop=110.0, tp1=85.0, tp2=70.0)
    assert J.dec_resolve_row(s, bars([(101, 86, 90)]), T0 + M)["status"] == "abierta"
    r = J.dec_resolve_row(s, bars([(101, 86, 90)]), T0 + J.DEC_EXPIRA_MS + 1)
    assert r["result"] == "expiro" and r["r"] == 1.0


def test_record_resolve_track():
    db = sqlite3.connect(":memory:")
    dec = {"accion": "LONG", "desde_ms": T0, "precio_desde": 100.0, "setup": {"entry": 100.0, "stop": 90.0, "tp1": 115.0, "tp2": 130.0}}
    assert J.dec_record(db, dec) and not J.dec_record(db, dec)
    assert not J.dec_record(db, {"accion": "ESPERAR"})
    tr = J.track_record(db)
    assert tr["n"] == 0 and tr["abiertas"] == 1 and tr["pct_tp"] is None
    a = bars([(131, 99, 120)])
    assert J.dec_resolve(db, a, a, T0 + M) == 1
    tr = J.track_record(db)
    assert tr["n"] == 1 and tr["conteos"]["tp2"] == 1 and tr["muestra_suficiente"] is False
    assert tr["pct_tp"] is None and tr["exp_r"] is None and "insuficiente" in tr["nota"]


def test_track_enough_sample():
    db = sqlite3.connect(":memory:")
    J.dec_ensure(db)
    for i in range(30):
        db.execute("INSERT INTO decisions(desde_ms, dir, entry, stop, tp1, status, result, r) VALUES(?,?,?,?,?,?,?,?)",
                   (T0 + i, 1, 100, 90, 115, "cerrada", "tp1" if i < 12 else "stop", 1.5 if i < 12 else -1.0))
    tr = J.track_record(db)
    assert tr["muestra_suficiente"] and tr["pct_tp"] == 40.0 and tr["exp_r"] == 0.0
