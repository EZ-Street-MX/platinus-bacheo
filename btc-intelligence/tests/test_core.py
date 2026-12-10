"""Pruebas del núcleo. Los datos aquí son SINTÉTICOS y solo verifican lógica, no rentabilidad."""
import math
import random

import numpy as np
import pytest

from btcintel import indicators as ind
from btcintel.bars import Bar, BarSeries, bars_to_arrays, kline_to_bar, resample
from btcintel.book import LiquidityTracker, OrderBook
from btcintel.features import bar_evidence, compute
from btcintel.signals import build_signal, combine


def rw_bars(n=600, seed=1, tf=60_000):
    r = random.Random(seed)
    px, out = 100_000.0, []
    for i in range(n):
        o = px
        px *= math.exp(r.gauss(0, 0.001))
        v = abs(r.gauss(50, 15)) + 1
        out.append(Bar(i * tf, o, max(o, px) * 1.0002, min(o, px) * 0.9998, px, v, v * r.uniform(0.2, 0.8), 10))
    return out


def test_no_lookahead():
    """El puntaje en i debe ser idéntico usando toda la serie o solo hasta i: ninguna característica mira al futuro."""
    bars = rw_bars(500)
    full = compute(bars_to_arrays(bars))
    for i in (60, 150, 299, 420, 499):
        trunc = compute(bars_to_arrays(bars[: i + 1]))
        a = [(e.key, e.direction, round(e.strength, 9)) for e in bar_evidence(full, i)]
        b = [(e.key, e.direction, round(e.strength, 9)) for e in bar_evidence(trunc, i)]
        assert a == b, i


def test_aggressor_convention_and_gaps():
    s = BarSeries(1000)
    s.add_trade(0, 100, 2, False)      # comprador agresivo
    s.add_trade(500, 101, 1, True)     # vendedor agresivo (buyer is maker)
    s.add_trade(3200, 99, 1, False)    # salta 2 velas vacías
    bars = list(s.bars)
    assert bars[0].v == 3 and bars[0].bv == 2 and bars[0].delta == 1
    assert [b.t for b in bars] == [0, 1000, 2000, 3000]
    assert bars[1].v == 0 and bars[1].c == 101


def test_resample_and_kline_us():
    bars = [Bar(i * 1000, 1 + i, 2 + i, 0.5, 1.5 + i, 1, 0.5, 1) for i in range(10)]
    r = resample(bars, 5000)
    assert len(r) == 2 and r[0].v == 5 and r[0].o == 1 and r[0].c == 5.5 and r[0].h == 6
    k = [1_700_000_000_000_000, "1", "2", "0.5", "1.5", "10", 0, "0", 7, "6"]
    b = kline_to_bar(k)
    assert b.t == 1_700_000_000_000 and b.bv == 6 and b.n == 7


def test_indicators():
    c = np.linspace(100, 200, 100)
    r = ind.rsi(c)
    assert r[-1] == 100
    h = l = cc = np.full(50, 10.0)
    assert np.nanmax(ind.atr(h, l, cc)) == 0
    e = ind.ema(np.array([1.0, 2, 3]), 3)
    assert e[1] == pytest.approx(1.5) and e[2] == pytest.approx(2.25)
    t = np.array([0, 60_000, 86_400_000], dtype=float)
    vw = ind.vwap(t, np.array([10.0, 20, 30]), np.array([10.0, 20, 30]), np.array([10.0, 20, 30]), np.array([1.0, 1, 1]))
    assert vw[1] == 15 and vw[2] == 30          # reinicio diario UTC


def _snap(u):
    return {"lastUpdateId": u, "bids": [["100", "1"], ["99", "2"]], "asks": [["101", "1"], ["102", "3"]]}


def test_book_sync_futures():
    b = OrderBook("futures")
    b.load_snapshot(_snap(10))
    assert b.apply({"U": 5, "u": 9, "pu": 4, "b": [], "a": []})        # viejo: se ignora
    assert b.apply({"U": 9, "u": 12, "pu": 8, "b": [["100", "5"]], "a": []}) and b.synced
    assert b.bids[100.0] == 5
    assert b.apply({"U": 13, "u": 14, "pu": 12, "b": [["99", "0"]], "a": []})
    assert 99.0 not in b.bids
    assert not b.apply({"U": 20, "u": 21, "pu": 19, "b": [], "a": []})  # hueco => resincronizar
    assert not b.synced


def test_book_sync_spot():
    b = OrderBook("spot")
    b.load_snapshot(_snap(10))
    assert not b.apply({"U": 12, "u": 13, "b": [], "a": []})            # el primero debe cubrir lastUpdateId+1
    b.load_snapshot(_snap(10))
    assert b.apply({"U": 11, "u": 13, "b": [], "a": [["101", "0"]]}) and b.synced
    assert b.best() == (100.0, 102.0)
    assert not b.apply({"U": 15, "u": 16, "b": [], "a": []})


def test_imbalance_and_walls():
    b = OrderBook("futures")
    bids = [[str(100_000 - k), "0.5"] for k in range(1, 60)] + [["99950", "40"]]
    asks = [[str(100_000 + k), "0.5"] for k in range(1, 60)]
    b.load_snapshot({"lastUpdateId": 1, "bids": bids, "asks": asks})
    b.apply({"U": 1, "u": 2, "pu": 0, "b": [], "a": []})
    assert b.imbalance(0.001) > 0.3
    lt = LiquidityTracker(k=8, min_usd=1_000_000)
    walls = lt.update(b, 0, 100_000)
    assert len(walls) == 1 and walls[0].price == 99950
    b.apply({"U": 2, "u": 3, "pu": 2, "b": [["99950", "0"]], "a": []})
    lt.update(b, 5000, 100_000)
    ev = lt.events[-1]
    assert ev["type"] == "retirado" and ev["spoof_like"] is True


def test_signal_structure_and_no_fake_probability():
    f = compute(bars_to_arrays(rw_bars(400)))
    s = build_signal("5m", f, [], None, {})
    assert s["bias"] in ("alcista", "bajista", "neutral")
    assert 0 <= s["intensity"] <= 100 and s["calibrated"] is None
    if s["bias"] != "neutral":
        assert s["stop"] and s["invalidation"]
        assert (s["stop"] < s["price"]) == (s["bias"] == "alcista")
    assert build_signal("30s", None, [])["phase"] == "calentando"


def test_absorption_detected():
    bars = rw_bars(200, seed=3)
    for k in range(3):     # ventas agresivas enormes sin que el precio baje
        b = bars[-3 + k]
        b.v, b.bv = 400.0, 20.0
        b.c = b.o
    f = compute(bars_to_arrays(bars))
    keys = {(e.key, e.direction) for e in bar_evidence(f, len(bars) - 1)}
    assert ("absorcion", 1) in keys


def test_combine_bounds():
    from btcintel.features import Evidence
    evs = [Evidence("x", 1, 1.0, "anticipa", "", 5.0)] * 5
    assert 0.99 < combine(evs) <= 1.0
    assert combine([]) == 0.0
