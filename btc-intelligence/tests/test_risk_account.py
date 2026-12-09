import asyncio
import hashlib
import hmac
import json
from urllib.parse import parse_qsl, urlparse

import httpx
import pytest

from btcintel.account import BinanceAccount, sign
from btcintel.risk import evaluate, liquidation_price, position_guidance, targets, technical_stop


def test_liquidation_formula():
    # ×10 largo: ≈ entrada·0.9/0.996 ; ×1 largo no se liquida
    assert liquidation_price(100_000, 1, 10) == pytest.approx(100_000 * 0.9 / 0.996)
    assert liquidation_price(100_000, -1, 10) == pytest.approx(100_000 * 1.1 / 1.004)
    assert liquidation_price(100_000, 1, 1) == 0.0


def test_high_leverage_liquidates_before_stop():
    ev = evaluate(100, 100, 1, 100_000, 99_000, 101_500, 102_500)   # stop 1 %, ×100 → liquida ~0.6 %
    assert ev["level"] == "peligro" and "ANTES" in ev["warnings"][0]
    assert ev["max_safe_leverage"] <= 52


def test_reasonable_trade_is_ok():
    ev = evaluate(100, 3, 1, 100_000, 99_000, 101_500, 102_500)
    assert ev["level"] == "ok", ev["warnings"]
    assert ev["notional"] == 300 and ev["loss_usdt"] == pytest.approx(300 * 0.01 + 300 * 0.001, rel=1e-6)
    assert ev["liq"] < ev["stop"]


def test_balance_check():
    ev = evaluate(1000, 2, 1, 100_000, 99_000, 101_500, 102_500, available=200)
    assert ev["level"] == "peligro" and any("disponible" in w for w in ev["warnings"])


def test_technical_stop_bounds_and_side():
    sig = {"atr": 400.0, "bias": "neutral", "levels": {"supports": [99_800.0], "resistances": [100_900.0]}}
    st, why = technical_stop(100_000, 1, sig)
    assert 100_000 - 3 * 400 <= st <= 100_000 - 0.75 * 400 and "soporte" in why
    st2, _ = technical_stop(100_000, -1, sig)
    assert st2 > 100_000
    tp1, tp2 = targets(100_000, 1, st, sig)
    assert tp1 > 100_000 and tp2 >= tp1 or tp2 > 100_000


def test_guidance_warns_missing_stop_and_signals_against():
    pos = {"amt": 0.01, "entry": 100_000, "liq": 91_000}
    sigs = {h: {"bias": "bajista", "intensity": 60, "atr": 300.0, "levels": {"supports": [], "resistances": []}}
            for h in ("5m", "15m", "1h")}
    g = position_guidance(pos, 100_000, sigs, [])
    kinds = [m[0] for m in g["messages"]]
    assert not g["has_stop"] and kinds[0] == "peligro" and "riesgo" in kinds
    g2 = position_guidance(pos, 100_000, sigs, [{"type": "STOP_MARKET", "side": "SELL", "stopPrice": 99_000}])
    assert g2["has_stop"]


# ----- cuenta: servidor Binance simulado -----
SECRET = "s3cr3t"


def fake_binance(restrictions: dict, calls: list, algo_orders=()):
    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        u = urlparse(str(req.url))
        q = dict(parse_qsl(u.query))
        if u.path == "/fapi/v1/time":
            return httpx.Response(200, json={"serverTime": 1_700_000_000_000})
        # verificar firma HMAC como lo hace Binance
        raw = u.query.rsplit("&signature=", 1)
        assert hmac.new(SECRET.encode(), raw[0].encode(), hashlib.sha256).hexdigest() == raw[1]
        assert req.headers["X-MBX-APIKEY"] == "KEY" and req.method == "GET"
        if u.path == "/sapi/v1/account/apiRestrictions":
            return httpx.Response(200, json=restrictions)
        if u.path == "/fapi/v3/account":
            return httpx.Response(200, json={"totalWalletBalance": "500", "availableBalance": "420",
                                             "totalUnrealizedProfit": "3.5", "totalMarginBalance": "503.5"})
        if u.path == "/fapi/v2/positionRisk":
            return httpx.Response(200, json=[{"symbol": "BTCUSDT", "positionAmt": "0.010", "entryPrice": "100000",
                                              "markPrice": "100350", "unRealizedProfit": "3.5", "liquidationPrice": "90500",
                                              "leverage": "10", "marginType": "isolated", "notional": "1003.5",
                                              "isolatedMargin": "100"}])
        if u.path == "/fapi/v1/openOrders":
            return httpx.Response(200, json=[])
        if u.path == "/fapi/v1/openAlgoOrders":
            assert q["symbol"] == "BTCUSDT"
            return httpx.Response(200, json=list(algo_orders))
        if u.path == "/fapi/v1/userTrades":
            return httpx.Response(200, json=[{"time": 1, "side": "BUY", "price": "100000", "qty": "0.01", "realizedPnl": "0",
                                              "commission": "0.4", "commissionAsset": "USDT"}])
        if u.path == "/fapi/v1/income":
            return httpx.Response(200, json=[{"time": 1, "incomeType": "FUNDING_FEE", "income": "-0.01", "asset": "USDT"}])
        return httpx.Response(404, json={"code": -1, "msg": "?"})
    return httpx.MockTransport(handler)


def test_sign_matches_hmac():
    q = sign("k", {"a": 1, "b": "x"})
    assert q.startswith("a=1&b=x&signature=") and len(q.split("signature=")[1]) == 64


def test_read_only_key_works():
    calls = []
    acc = BinanceAccount("https://api", "https://fapi", "BTCUSDT", fake_binance({"enableReading": True}, calls), "KEY", SECRET)

    async def go():
        assert await acc.check_permissions()
        await acc.refresh(slow=True)
    asyncio.run(go())
    st = acc.public()
    assert st["status"] == "ok" and st["available"] == 420 and st["positions"][0]["leverage"] == 10
    assert st["positions"][0]["liq"] == 90500 and st["income"][0]["type"] == "FUNDING_FEE"
    assert "KEY" not in json.dumps(st) and SECRET not in json.dumps(st)     # la clave nunca sale
    assert all(c.method == "GET" for c in calls)


def test_trading_key_is_refused():
    calls = []
    acc = BinanceAccount("https://api", "https://fapi", "BTCUSDT",
                         fake_binance({"enableReading": True, "enableFutures": True}, calls), "KEY", SECRET)
    ok = asyncio.run(acc.check_permissions())
    assert not ok and acc.public()["status"] == "rechazada" and "operar futuros" in acc.public()["msg"]
    assert acc._secret == ""                                     # se descarta el secreto
    assert not any("/fapi/v3/account" in str(c.url) for c in calls)


def test_recommended_leverage_limits_loss():
    ev = evaluate(100, 50, 1, 100_000, 99_300, 101_050, 101_750)      # stop 0.7 %
    assert ev["rec_leverage"] <= 13 and ev["rec_leverage"] <= ev["max_safe_leverage"]
    ev2 = evaluate(100, ev["rec_leverage"], 1, 100_000, 99_300, 101_050, 101_750)
    assert ev2["loss_pct_margin"] <= 10.0


def test_tp2_never_before_tp1():
    sig = {"levels": {"resistances": [100_650.0]}}
    tp1, tp2 = targets(100_000, 1, 99_600, sig)    # R=400: tp1=100600, resistencia a 1.6R
    assert tp2 >= tp1


def test_guidance_ignores_trailing_stop_without_price():
    from btcintel.risk import position_guidance
    pos = {"symbol": "BTCUSDT", "amt": 0.01, "entry": 100_000.0, "liq": 91_000.0, "leverage": 10}
    oo = [{"type": "TRAILING_STOP_MARKET", "side": "SELL", "stopPrice": "0"},
          {"type": "STOP_MARKET", "side": "SELL", "stopPrice": "98000"}]
    g = position_guidance(pos, 100_000.0, {}, oo)
    assert not any("liquidarían" in m for _, m in g["messages"])
    assert any("98,000" in m for _, m in g["messages"])


def test_algo_stop_orders_protect_the_matching_position():
    algo_orders = [
        {"orderType": "TAKE_PROFIT_MARKET", "side": "SELL", "positionSide": "LONG", "triggerPrice": "110000"},
        {"orderType": "STOP_MARKET", "side": "SELL", "positionSide": "LONG", "triggerPrice": "98000",
         "quantity": "0.01", "reduceOnly": True},
        {"orderType": "STOP_MARKET", "side": "SELL", "positionSide": "SHORT", "triggerPrice": "99500"},
        {"orderType": "TRAILING_STOP_MARKET", "side": "SELL", "positionSide": "LONG", "triggerPrice": "0"},
    ]
    transport = fake_binance({"enableReading": True}, [], algo_orders)
    account = BinanceAccount("https://api", "https://fapi", "BTCUSDT", transport, "KEY", SECRET)
    asyncio.run(account.refresh(slow=False))
    state = account.public()
    orders = state["open_orders"]
    assert [order["type"] for order in orders] == [order["orderType"] for order in algo_orders]
    assert orders[1]["qty"] == 0.01
    position = state["positions"][0] | {"positionSide": "LONG"}
    guidance = position_guidance(position, 100_000, {}, orders)
    assert "98,000" in guidance["messages"][0][1]
    assert not position_guidance(position, 100_000, {}, [orders[0], orders[2]])["has_stop"]
    trailing = position_guidance(position, 100_000, {}, [orders[3]])
    assert trailing["has_stop"] and "precio de disparo variable" in trailing["messages"][0][1]
