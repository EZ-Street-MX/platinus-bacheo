import json
import random
import time
import tracemalloc

import numpy as np
import pytest
from btcintel import footprint as fpm
from btcintel import tools as tl
from btcintel.config import Settings
from btcintel.engine import Engine
from btcintel.indicators import macd as macd_ind

T0 = 1_700_000_000_000 - 1_700_000_000_000 % 3_600_000


def mk_engine(tmp_path, n=3000, seed=1):
    cfg = Settings()
    cfg.mode, cfg.db_path = "sim", tmp_path / "e.sqlite"
    e = Engine(cfg)
    r = random.Random(seed)
    px = 100_000.0
    for i in range(n):
        px += r.gauss(0, 3)
        e.on_trade(T0 + i * 1000, round(px, 1), round(r.uniform(0.001, 0.5), 4), r.random() < 0.5)
    return e


def test_footprint_sums_and_delta(tmp_path):
    e = mk_engine(tmp_path)
    for tf in ("1m", "5m", "15m"):
        bars = e.fp.bars_tf(tf, 300)
        assert bars
        for b in bars:
            assert sum(l[1] + l[2] for l in b["levels"]) == pytest.approx(b["v"], abs=1e-4)
            assert b["delta"] == pytest.approx(sum(l[1] - l[2] for l in b["levels"]), abs=1e-4)
            assert all(l[0] % fpm.TF_STEP[tf] == 0 for l in b["levels"])
            assert b["l"] <= b["o"] <= b["h"] and b["l"] <= b["c"] <= b["h"]
    # contra las velas del motor: volumen y delta coinciden (1m)
    candles = {b.t: b for b in e.series[60_000].bars}
    for b in e.fp.bars_tf("1m", 300):
        c = candles[b["t"]]
        assert b["v"] == pytest.approx(c.v, abs=1e-3)
        assert b["delta"] == pytest.approx(c.delta, abs=1e-3)
        assert (b["o"], b["h"], b["l"], b["c"]) == (c.o, c.h, c.l, c.c)


def test_footprint_cvd_matches_candles(tmp_path):
    e = mk_engine(tmp_path)
    for tf, ms in (("1m", 60_000), ("5m", 300_000), ("1h", 3_600_000)):
        fp_cvd = sum(b["delta"] for b in e.fp.bars_tf(tf, 300))
        cd = sum(b.delta for b in e.series[ms].bars if b.t >= e.fp.bars_tf(tf, 300)[0]["t"])
        assert fp_cvd == pytest.approx(cd, abs=1e-2)


def test_footprint_aggressor_convention():
    f = fpm.Footprint()
    f.add(T0, 100_002.0, 1.0, False)   # m False = comprador agresivo
    f.add(T0 + 1, 100_002.0, 2.0, True)
    b = f.bars_tf("1m", 1)[0]
    assert b["levels"] == [[100_000.0, 1.0, 2.0]] or b["levels"][0][1:] == [1.0, 2.0]
    assert b["delta"] == -1.0


def test_hist_backfill_no_double_count():
    f = fpm.Footprint()
    f.add(T0 + 5000, 100_000.0, 1.0, False)            # en vivo
    f.add(T0 + 1000, 100_000.0, 1.0, False, hist=True)  # histórico anterior: entra
    f.add(T0 + 6000, 100_000.0, 1.0, False, hist=True)  # posterior al inicio en vivo: se ignora
    assert f.bars_tf("1m", 1)[0]["v"] == 2.0 and f.first_ms == T0 + 1000


def test_value_area_constructed():
    # perfil: 9 niveles de 10 USD, volumen total 100; POC en el nivel 4
    vols = [2, 5, 10, 15, 30, 15, 10, 8, 5]
    lv = [[100_000.0 + i * 10, v / 2, v / 2] for i, v in enumerate(vols)]
    va = fpm.value_area(lv, 10.0)
    assert va["poc"] == 100_040.0
    # 30 -> arriba +15+10 (55) -> abajo (25 > 13) +15 = 70 >= 70, se detiene: VAL = nivel 3, VAH = nivel 6
    assert va["val"] == 100_030.0 and va["vah"] == 100_060.0


def test_vprofile_from_trades_and_candles(tmp_path):
    e = mk_engine(tmp_path)
    v = tl.vprofile(e, T0, T0 + 3000 * 1000, 10.0)
    assert v["fuente"] == "operaciones" and v["step"] == 10.0
    assert v["val"] <= v["poc"] <= v["vah"]
    assert sum(l[1] + l[2] for l in v["levels"]) == pytest.approx(sum(b.v for b in e.series[60_000].bars if T0 <= b.t < T0 + 3_000_000), abs=1e-2)
    # rango no cubierto por el footprint -> velas (aproximado)
    e.fp.first_ms = T0 + 1_000_000
    v2 = tl.vprofile(e, T0, T0 + 3000 * 1000, 10.0)
    assert v2["fuente"] == "velas" and v2["aproximado"] is True and v2["poc"] is not None


def test_macd_matches_reference(tmp_path):
    e = mk_engine(tmp_path, n=6000)
    pts = tl.macd(e, "1m", 50)["points"]
    c = np.array([b.c for b in e.series[60_000].bars])

    def ema(x, n):                          # EMA estándar, semilla = primer valor
        a, out = 2 / (n + 1), [x[0]]
        for v in x[1:]:
            out.append(a * v + (1 - a) * out[-1])
        return np.array(out)
    line = ema(c, 12) - ema(c, 26)
    sig = ema(line, 9)
    assert len(pts) == 50
    assert np.allclose([p[1] for p in pts], line[-50:]) and np.allclose([p[2] for p in pts], sig[-50:])
    assert np.allclose([p[3] for p in pts], (line - sig)[-50:])
    assert np.allclose(macd_ind(c)[0], line)
    # hist con datos fijos (tendencia lineal): MACD positivo
    fixed = ema(np.arange(100.0), 12) - ema(np.arange(100.0), 26)
    assert fixed[-1] > 0


def test_memory_24h(tmp_path):
    f = fpm.Footprint()
    r = random.Random(3)
    px = 100_000.0
    tracemalloc.start()
    t0 = time.perf_counter()
    for i in range(1440 * 60):                       # 24 h, 60 operaciones por minuto
        px += r.gauss(0, 1.5)
        f.add(T0 + i * 1000, round(px, 1), 0.01, r.random() < 0.5)
    dt = (time.perf_counter() - t0) / (1440 * 60)
    mem = tracemalloc.get_traced_memory()[0]
    tracemalloc.stop()
    assert mem < 60e6, mem                            # 24 h de footprint 1m: decenas de MB como máximo
    assert dt < 0.0002                                # coste por operación << 40 ms de ciclo
    assert len(f.bars_tf("1h", 300)) == 24


def test_oi_liq_bigtrades_liqmap(tmp_path):
    e = mk_engine(tmp_path)
    now = e.now()
    for k in range(20):
        e.on_oi(now - (20 - k) * 300_000, 80_000 + k * 10.0)
    p = tl.oi(e, "15m", 100)["points"]
    assert p and all(len(x) == 3 and x[2] > 0 for x in p)
    assert tl.oi(e, "5m", 5)["points"].__len__() == 5
    e.on_liquidation(now - 1000, "SELL", 100_000.0, 2.0, "binance")
    e.on_liquidation(now - 500, "BUY", 100_010.0, 1.0, "bybit")
    liq = tl.liquidations(e, 1)["real"]
    assert [x["side"] for x in liq] == ["long", "short"] and all(x["real"] and x["venue"] for x in liq)
    e.price = 100_000.0
    e._context_tick(now)
    m = tl.liqmap(e, 24)
    assert m["estimado"] is True and m["supuestos"] and "bins" in m["actual"] and len(m["historial"]) == 1
    json.dumps(m)
    e.on_trade(now, 100_000.0, 50.0, False)
    e.on_trade(now + 1000, 100_000.0, 0.01, False)     # cierra el barrido
    bt = tl.bigtrades(e, 1)
    assert bt["items"] and bt["items"][-1]["side"] == "buy" and bt["items"][-1]["usd"] == 5_000_000


def _drain(ws, want, n=60):
    got = {}
    for _ in range(n):
        m = ws.receive_json()
        got.setdefault(m["type"], m)
        if want <= set(got):
            break
    return got


def test_endpoints_and_ws_in_sim(tmp_path, monkeypatch):
    monkeypatch.setenv("BTCI_MODE", "sim")
    monkeypatch.setenv("BTCI_DB", str(tmp_path / "s.sqlite"))
    from btcintel.server import create_app
    from fastapi.testclient import TestClient
    app = create_app(Settings())
    with TestClient(app) as c:
        time.sleep(3)
        eng = app.state.engine
        for tf in ("1m", "5m", "15m", "1h"):
            j = c.get(f"/api/footprint?tf={tf}&limit=5").json()
            assert j["tf"] == tf and j["step"] == fpm.TF_STEP[tf] and j["bars"] and j["desde_ms"]
            assert set(j["bars"][0]) == {"t", "o", "h", "l", "c", "v", "delta", "poc", "levels"}
        assert c.get("/api/footprint?tf=2m").status_code == 400
        assert c.get("/api/footprint?limit=9999").json()["bars"]
        vp = c.get("/api/vprofile").json()
        assert vp["fuente"] in ("operaciones", "velas") and vp["levels"] and vp["poc"]
        assert c.get("/api/oi?tf=5m&limit=10").json()["points"]
        assert "real" in c.get("/api/liquidations?hours=48").json()
        lmj = c.get("/api/liqmap?hours=24").json()
        assert lmj["estimado"] is True and lmj["historial"]
        assert "items" in c.get("/api/bigtrades").json()
        assert len(c.get("/api/macd?tf=1m&limit=20").json()["points"]) == 20
        with c.websocket_connect("/ws") as ws:
            assert ws.receive_json()["type"] == "snapshot"
            fpm_ = _drain(ws, {"fp"})
            assert fpm_["fp"]["tf"] in ("1m", "5m", "15m") and "levels" in fpm_["fp"]["bar"]
            now = eng.now()
            c.portal.call(eng.on_liquidation, now, "SELL", 100_000.0, 1.0, "binance")
            c.portal.call(eng.on_oi, now, 81_000.0)
            c.portal.call(eng.on_trade, now, 100_000.0, 500.0, False)
            c.portal.call(eng.on_trade, now + 500, 100_000.0, 0.01, True)
            got = _drain(ws, {"liq", "oi", "trade_big"}, 400)
        assert got["liq"]["item"]["real"] is True and got["liq"]["item"]["side"] == "long"
        assert len(got["oi"]["point"]) == 3
        assert got["trade_big"]["item"]["side"] == "buy"
