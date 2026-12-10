from btcintel.book import OrderBook
from btcintel.liqmap import estimate_map, icebergs, magnet_evidence, magnets
from btcintel.risk import liquidation_price

LEV = {10: 0.5, 25: 0.5}


def _buy_scenario(extra=()):
    oi = [(0, 1000.0), (60_000, 1100.0)]
    trades = [(10_000, 100_000.0, 5.0, False), (30_000, 100_000.0, 5.0, False), (70_000, 100_000.0, 1.0, False)] + list(extra)
    return oi, trades


def _near(m, p, side="long_usd"):
    return sum(b[side] for b in m["bins"] if abs(b["price"] - p) <= m["bin_usd"])


def test_long_clusters_at_right_distance():
    oi, tr = _buy_scenario()
    m = estimate_map(oi, tr, price=100_000.0, weights=LEV)
    assert m["estimado"]
    for lev in (10, 25):
        lp = liquidation_price(100_000.0, 1, lev)
        assert lp < 100_000
        assert abs(_near(m, lp) - 100 * 100_000 * 0.5) < 1
    assert all(b["short_usd"] == 0 for b in m["bins"])
    mg = magnets(m, 100_000.0)
    assert mg["down"] and not mg["up"] and mg["down"][0]["dist_pct"] < 0
    ev = magnet_evidence(m, 100_000.0, near_pct=15, min_usd=1e6)
    assert ev and ev[0].kind == "contexto" and ev[0].weight == 0


def test_sell_delta_gives_shorts_above():
    oi = [(0, 1000.0), (60_000, 1100.0)]
    tr = [(10_000, 100_000.0, 5.0, True)]
    m = estimate_map(oi, tr, price=100_000.0, weights=LEV)
    assert all(b["price"] > 100_000 and b["long_usd"] == 0 for b in m["bins"])


def test_crossed_removed():
    oi, tr = _buy_scenario(extra=[(80_000, 95_000.0, 1.0, True)])
    m = estimate_map(oi, tr, price=100_000.0, weights=LEV)
    assert _near(m, liquidation_price(100_000.0, 1, 25)) == 0
    assert _near(m, liquidation_price(100_000.0, 1, 10)) > 0


def test_real_liquidations_subtracted():
    oi, tr = _buy_scenario()
    lp = liquidation_price(100_000.0, 1, 10)
    m = estimate_map(oi, tr, [(65_000, "SELL", lp, 1.0)], price=100_000.0, weights=LEV)
    assert abs(_near(m, lp) - (5e6 - lp)) < 1


def test_causal():
    oi, tr = _buy_scenario()
    m1 = estimate_map(oi, tr, price=100_000.0, weights=LEV, now=60_000)
    oi2 = oi + [(120_000, 1500.0)]
    tr2 = tr + [(100_000, 90_000.0, 50.0, False)]
    m2 = estimate_map(oi2, tr2, price=100_000.0, weights=LEV, now=60_000)
    assert m1["bins"] == m2["bins"]


def _book(qty):
    b = OrderBook()
    b.bids = {99_999.9: qty, 99_999.8: qty}
    b.asks = {100_000.0: qty, 100_000.1: qty}
    return b


def test_iceberg_detected_and_normal_book_clean():
    # 10 BTC mostrados a 100000.0 (ask), se ejecutan 80 BTC comprando => 7 repuestos
    tr = [(i * 1000, 100_000.0, 8.0, False) for i in range(10)]
    ev = icebergs(tr, _book(10.0))
    assert len(ev) == 1 and ev[0]["side"] == "sell" and ev[0]["refills"] == 7 and ev[0]["price"] == 100_000.0
    # flujo normal: ejecutado ≲ mostrado
    tr2 = [(i * 1000, 100_000.0, 1.0, False) for i in range(5)] + [(9000, 99_999.9, 2.0, True)]
    assert icebergs(tr2, _book(10.0)) == []


def test_iceberg_causal():
    tr = [(i * 1000, 100_000.0, 8.0, False) for i in range(10)]
    assert icebergs(tr, _book(10.0), now=2000) == []
