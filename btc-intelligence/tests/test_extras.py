"""Fuentes de contexto adicionales: parsers con respuestas simuladas, causalidad, peso 0, grabación/lectura, libro por bins."""
import json
import random
import sqlite3
import zlib

import numpy as np
import pytest

from btcintel import extras as ex
from btcintel import learn
from btcintel.book import BinnedBook, OrderBook
from btcintel.config import Settings
from btcintel.engine import Engine
from btcintel.feeds.extra import parse_coinbase_ticker, parse_dvol, parse_futdata
from btcintel.signals import MICRO_W

T0 = 1_800_000_000_000


def mk_engine(tmp_path, name="e.sqlite"):
    cfg = Settings()
    cfg.db_path = tmp_path / name
    return Engine(cfg)


# ---------------- parsers (formatos de la documentación oficial; ver DECISIONS.md)
def test_parse_futdata_formats():
    ls = [{"symbol": "BTCUSDT", "longShortRatio": "1.8105", "longAccount": "0.6442", "shortAccount": "0.3558", "timestamp": 1000000},
          {"symbol": "BTCUSDT", "longShortRatio": "1.9", "longAccount": "0.65", "shortAccount": "0.35", "timestamp": 1300000}]
    out = parse_futdata("ls_global", ls, recv_ms=1_400_000)
    assert out == [(1_300_000, 1.8105), (1_400_000, 1.9)]                     # causal: nunca > instante de recepción
    tk = [{"buySellRatio": "1.5586", "buyVol": "387.3", "sellVol": "248.5", "timestamp": 5}]
    assert parse_futdata("taker", tk, 10**9)[0][1] == 1.5586
    bs = [{"indexPrice": "34400.1", "contractType": "PERPETUAL", "basisRate": "0.0004", "futuresPrice": "34414", "annualizedBasisRate": "",
           "basis": "13.9", "pair": "BTCUSDT", "timestamp": 7}]
    assert parse_futdata("basis", bs, 10**9)[0][1] == 0.0004
    assert parse_futdata("basis", [{"timestamp": 1}, {"basisRate": "x", "timestamp": 2}], 10**9) == []   # basura: se ignora


def test_parse_coinbase_and_dvol():
    m = {"type": "ticker", "sequence": 1, "product_id": "BTC-USD", "price": "43000.10", "time": "2024-01-01T00:00:00.500000Z"}
    ts, px = parse_coinbase_ticker(m)
    assert px == 43000.10 and ts == 1704067200500
    assert parse_coinbase_ticker({"type": "subscriptions", "channels": []}) is None
    assert parse_coinbase_ticker({"type": "ticker", "price": "abc"}) is None
    r = {"jsonrpc": "2.0", "result": {"data": [[60_000, 50, 51, 49, 50.5], [120_000, 50.5, 52, 50, 51.0], [999_000_000, 1, 1, 1, 1]],
                                      "continuation": None}}
    assert parse_dvol(r, recv_ms=200_000) == [(120_000, 50.5), (180_000, 51.0)]   # solo velas ya cerradas
    assert parse_dvol({"error": {"code": 1}}, 10) == []


# ---------------- evidencias y causalidad
def _series(vals, step=300_000, t0=T0):
    return [(t0 + i * step, v) for i, v in enumerate(vals)]


def test_positioning_contrarian_and_causal():
    rng = np.random.default_rng(1)
    base = list(1.0 + rng.normal(0, 0.02, 100))
    s = _series(base + [1.8])
    T = s[-1][0]
    e = ex.positioning_evidence(s, T, "ls_global_extremo", True)
    assert e and e[0].direction == -1 and e[0].kind == "contexto"           # muy largo => lectura contraria
    assert ex.positioning_evidence(s, T, "ls_top_extremo", False)[0].direction == 1
    # causal: el resultado en T no cambia con datos posteriores
    fut = s + [(T + 300_000 * (k + 1), 0.2) for k in range(50)]
    assert [x.as_dict() for x in ex.positioning_evidence(fut, T, "ls_global_extremo", True)] == [x.as_dict() for x in e]
    assert ex.positioning_evidence(s[:20], s[19][0], "ls_global_extremo", True) == []   # pocos datos: nada


def test_taker_basis_premium_spot_perp():
    assert ex.taker_evidence(_series([1.0, 1.4, 1.5, 1.45], t0=T0), T0 + 900_000)[0].direction == 1
    assert ex.taker_evidence(_series([1.0, 0.6, 0.65, 0.7]), T0 + 900_000)[0].direction == -1
    assert ex.taker_evidence(_series([1.0, 1.0, 1.01]), T0 + 600_000) == []
    rng = np.random.default_rng(2)
    b = _series(list(0.0001 + rng.normal(0, 0.00002, 100)) + [0.0008])
    assert ex.basis_evidence(b, b[-1][0])[0].direction == -1
    prem = [(T0 + i * 10_000, float(rng.normal(0, 1))) for i in range(400)] + [(T0 + 400 * 10_000 + k * 10_000, 9.0) for k in range(3)]
    assert ex.premium_evidence(prem, prem[-1][0])[0].direction == 1
    # flujo: perp comprador fuerte, spot plano => frágil (-1); con spot igual de comprador => nada
    flow = [(T0 + (i + 1) * 60_000, 6e5, 1e6, 0.0, 1e6) for i in range(10)]
    assert ex.spot_perp_evidence(flow, flow[-1][0], 600_000)[0].direction == -1
    same = [(t, pn, pt, pn, pt) for t, pn, pt, _, _ in flow]
    assert ex.spot_perp_evidence(same, same[-1][0], 600_000) == []
    assert ex.spot_perp_evidence([(t, a, b_, 0, 0) for t, a, b_, _, _ in flow], flow[-1][0], 600_000) == []   # sin spot: nada


def test_dvol_context():
    d = _series(list(np.linspace(40, 50, 120)), step=60_000)
    c = ex.dvol_context(d, d[-1][0])
    assert c["regimen"] == "alta" and c["dvol"] == 50.0
    assert ex.dvol_context(d[:10], d[9][0]) is None


# ---------------- peso 0: el score no cambia
def test_weights_zero_everywhere_and_score_unchanged(tmp_path):
    assert all(MICRO_W[h][k] == 0.0 for h in MICRO_W for k in ("ls", "taker", "basis", "spot", "prem"))
    e = mk_engine(tmp_path)
    flow = [(T0 + (i + 1) * 60_000, 6e5, 1e6, 0.0, 1e6) for i in range(10)]
    e.x.flow.extend(flow)
    cand = e.x.candidates(flow[-1][0], 600_000)
    assert cand                                                       # hay evidencia candidata...
    assert e.x.live_evidence(flow[-1][0], 600_000, MICRO_W["5m"]) == []   # ...pero no entra al score en vivo
    # con peso > 0 (hipotético) sí entraría, y con peso 0 en learn se conserva sin afectar la línea base
    w = {**MICRO_W["5m"], "spot": 0.7}
    assert [x.weight for x in e.x.live_evidence(flow[-1][0], 600_000, w)] == [0.7]
    kept = ex.with_live_weights(cand, MICRO_W["5m"], drop_zero=False)
    assert kept and all(x.weight == 0 for x in kept)
    from btcintel.signals import combine
    assert combine(kept) == 0.0


def test_engine_signals_identical_with_extras(tmp_path):
    """Un tick completo con series de contexto cargadas da el mismo score que sin ellas (peso 0)."""
    from btcintel.bars import Bar
    def run(with_extras):
        e = mk_engine(tmp_path, f"x{with_extras}.sqlite")
        r = random.Random(5); px = 100_000.0; bars = []
        for k in range(300):
            o = px; px *= 1 + r.gauss(0, 0.0005)
            bars.append(Bar(1_700_000_000_000 + k * 5000, o, max(o, px), min(o, px), px, 10, 5, 10))
        for tf in e.series:
            e.backfill(tf, bars if tf == 5_000 else [])
        e.price = px
        if with_extras:
            now = int(__import__("time").time() * 1000)
            e.x.flow.extend([(now - (10 - i) * 60_000, 6e5, 1e6, 0.0, 1e6) for i in range(10)])
            for i in range(120):
                e.x.add(ex.K_LS_GLOBAL, now - (120 - i) * 300_000, 1.0 + (0.8 if i == 119 else 0.01 * (i % 3)))
        e.tick()
        return {h: s["score"] for h, s in e.signals.items()}
    assert run(False) == run(True)


# ---------------- motor: flujo spot/perp por minuto, prima, grabación
def test_engine_flow_premium_and_recording(tmp_path):
    e = mk_engine(tmp_path)
    base = 1_800_000_000_000
    e.price = 100_000.0
    e.on_trade(base + 1000, 100_000.0, 1.0, False, "fut")                 # perp compra 100k
    e.on_spot_trade(base + 2000, 100_010.0, 0.5, True)                    # spot vende 50k
    assert not e.series[60_000].bars or e.series[60_000].bars[-1].t <= base  # el spot NO entra a las velas
    e.on_spot_trade(base + 3000, 100_010.0, 0.5, True)
    e.on_cb(base + 3500, 100_030.0)
    rows = e.x.close_minutes(base + 60_000 + 2_000)
    assert len(rows) == 1 and rows[0][0] == (base // 60_000 + 1) * 60_000
    assert rows[0][1] == pytest.approx(1e5) and rows[0][3] == pytest.approx(-1.00010e5, rel=1e-3)
    e.on_trade(base + 1500, 100_000.0, 9.0, False, "fut")                 # dato tardío de minuto cerrado: descartado
    assert e.x.flow[-1][2] == pytest.approx(1e5)
    p = e.x.sample_premium(base + 4000, 100_000.0)
    assert p and p[1] == pytest.approx((100_030 / 100_010 - 1) * 1e4)     # usa el spot reciente como referencia
    assert e.on_ctx(base, ex.K_DVOL, 55.0) and not e.on_ctx(base, ex.K_DVOL, 56.0)   # duplicado/no posterior: se ignora
    assert not e.on_ctx(base, "otra_cosa", 1.0)


def test_record_and_read_back(tmp_path):
    e = mk_engine(tmp_path)
    e.on_ctx(1000, ex.K_LS_GLOBAL, 1.2)
    e.on_ctx(2000, ex.K_LS_GLOBAL, 1.3)
    e.store.add_ctx(1000, ex.K_LS_GLOBAL, 9.9)             # misma (clave, t): la base lo ignora (única)
    for k, v in zip(ex.K_FLOW, (1.0, 2.0, 3.0, 4.0)):
        e.store.add_ctx(60_000, k, v)
    e.store.flush()
    con = sqlite3.connect(e.cfg.db_path)
    xs, flow = learn.load_ctx(con)
    assert xs[ex.K_LS_GLOBAL] == [(1000, 1.2), (2000, 1.3)]
    assert flow == [(60_000, 1.0, 2.0, 3.0, 4.0)]
    assert learn.load_ctx(sqlite3.connect(":memory:")) == (None, [])        # base vieja sin tabla ctx


# ---------------- libro agregado por bins
def test_binned_book_matches_live_imbalance(tmp_path):
    r = random.Random(3)
    bk = OrderBook("futures")
    mid = 100_000.0
    for _ in range(3000):
        bk.bids[round(mid - 0.05 - r.uniform(0, 2500) + 0.0137, 4)] = r.uniform(0.01, 3)
        bk.asks[round(mid + 0.05 + r.uniform(0, 2500) + 0.0071, 4)] = r.uniform(0.01, 3)
    m, b, a = bk.bins()
    bb = BinnedBook(m, b, a)
    for band in (0.001, 0.005, 0.02):
        assert bb.imbalance(band) == pytest.approx(bk.imbalance(band), abs=2e-3)
    from btcintel import market as mk
    live = mk.book_evidence(bk, 1.0)
    binned = mk.book_evidence(bb, 1.0)
    assert [x.direction for x in live] == [x.direction for x in binned]


def test_engine_records_bins_and_learn_uses_them(tmp_path):
    e = mk_engine(tmp_path)
    e.cfg.record_book_every_s = 0.0
    e.book.bids = {99_990.0: 2.0, 99_900.0: 1.0}
    e.book.asks = {100_010.0: 1.0, 100_100.0: 0.5}
    e.book.synced = True
    e._record(10_000)
    e.store.flush()
    con = sqlite3.connect(e.cfg.db_path)
    t, mid, frac, bz, az = con.execute("SELECT t, mid, bin_frac, bids, asks FROM book_bins").fetchone()
    assert (t, mid, frac) == (10_000, 100_000.0, 0.0005)
    bids = json.loads(zlib.decompress(bz))
    assert len(bids) == 40 and bids[0] == 2.0 and bids[2] == 1.0          # 99990 -> bin 0; 99900 (0.1 %) -> bin 2


def test_config_flags_and_sim_mode(tmp_path, monkeypatch):
    s = Settings()
    assert s.extra_feeds and s.feed_futdata and s.feed_spot and s.feed_coinbase and s.feed_deribit and s.book_bins
    monkeypatch.setenv("BTCI_FEED_COINBASE", "0")
    monkeypatch.setenv("BTCI_EXTRA_FEEDS", "0")
    s2 = Settings()
    assert not s2.feed_coinbase and not s2.extra_feeds and s2.feed_deribit
    monkeypatch.setenv("BTCI_MODE", "sim")
    monkeypatch.setenv("BTCI_DB", str(tmp_path / "sim.sqlite"))
    e = Engine(Settings())
    snap = e.snapshot(1000)
    assert snap["extras"]["salud"] == {} and snap["extras"]["last"][ex.K_LS_GLOBAL] is None


def test_poll_backoff_does_not_crash():
    import asyncio
    import httpx
    from btcintel.feeds.extra import ExtraFeeds

    class FakeEngine:
        cfg = Settings()
        feeds = {}
        def feed(self, n):
            from btcintel.engine import FeedStatus
            return self.feeds.setdefault(n, FeedStatus(n))

    async def go():
        f = ExtraFeeds(FakeEngine(), httpx.AsyncClient())
        calls = {"n": 0}

        async def step():
            calls["n"] += 1
            raise httpx.ConnectError("boom")

        async def fake_sleep(w):
            if calls["n"] >= 3:
                raise asyncio.CancelledError
        import btcintel.feeds.extra as m
        orig = m.asyncio.sleep
        m.asyncio.sleep = fake_sleep
        try:
            with pytest.raises(asyncio.CancelledError):
                await f._poll("x_test", step, 300)
        finally:
            m.asyncio.sleep = orig
        st = FakeEngine.feeds["x_test"]
        assert not st.connected and "ConnectError" in st.error and st.reconnects == 3
    asyncio.run(go())


# ---------------- learn --from-db con contexto y bins (base SINTÉTICA generada aquí)
def _synth_db_with_extras(path, minutes):
    from test_learn import make_synthetic_db
    from btcintel.storage import Store
    make_synthetic_db(path, minutes)
    st = Store(path, "binance")
    rng = np.random.default_rng(11)
    t0 = 1_700_000_000_000
    for m in range(minutes):
        t = t0 + m * 60_000
        if m % 5 == 0:
            st.add_ctx(t + 30_000, ex.K_LS_GLOBAL, float(1.0 + rng.normal(0, 0.1)))
            st.add_ctx(t + 30_000, ex.K_BASIS, float(0.0002 + rng.normal(0, 0.0001)))
        for k, v in zip(ex.K_FLOW, (float(rng.normal(0, 1e5)), 1e6, float(rng.normal(0, 1e5)), 1e6)):
            st.add_ctx(t + 60_000, k, v)
        st.add_bins(t + 30_000, "futures", 100_000.0, 0.0005, [float(rng.uniform(1, 5))] * 40, [float(rng.uniform(1, 5))] * 40)
    st.flush()
    st.db.close()


def test_learn_from_db_uses_ctx_and_bins_causally(tmp_path):
    a, b = tmp_path / "a.sqlite", tmp_path / "b.sqlite"
    _synth_db_with_extras(a, 1500)
    _synth_db_with_extras(b, 2200)
    out = []
    for p in (a, b):
        con = sqlite3.connect(p)
        out.append(learn.build_db_dataset(con, "5m", 5))
        con.close()
    d = out[0]
    assert all(c in d["columns"] for c in ex.EXTRA_COLUMNS)                  # columnas candidatas aprendibles
    k = len(d["bars"]) - 1
    assert np.allclose(d["X"][:k], out[1]["X"][:k]) and np.allclose(d["base"][:k], out[1]["base"][:k])
    j = [d["columns"].index(c) for c in ex.EXTRA_COLUMNS]
    assert np.abs(d["X"][:, j]).sum() > 0                                    # alguna evidencia de contexto aparece
    # peso 0: la línea base de reglas es idéntica con o sin contexto grabado
    plain = tmp_path / "p.sqlite"
    from test_learn import make_synthetic_db
    make_synthetic_db(plain, 1500)
    c = sqlite3.connect(plain)
    base_plain = learn.build_db_dataset(c, "5m", 5)
    c.close()
    n = min(len(d["bars"]), len(base_plain["bars"]))
    # (el desequilibrio por bins difiere del libro crudo sintético, así que se compara con contexto desactivado)
    con = sqlite3.connect(a)
    con.execute("DELETE FROM ctx")
    con.commit()
    no_ctx = learn.build_db_dataset(con, "5m", 5)
    con.close()
    assert np.allclose(no_ctx["base"][:n], d["base"][:n]) and "ls_global_extremo|contexto" not in no_ctx["columns"]
