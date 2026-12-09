import pytest

from btcintel import engine as engine_module
from btcintel.config import Settings
from btcintel.engine import Engine
from btcintel.risk import evaluate


@pytest.mark.parametrize(("side", "stop", "tp1", "tp2", "breakeven"), [
    (1, 99_000, 101_500, 102_500, 100_100),
    (-1, 101_000, 98_500, 97_500, 99_900),
])
def test_plan_estimates_net_reward_and_breakeven(side, stop, tp1, tp2, breakeven):
    plan = evaluate(100, 3, side, 100_000, stop, tp1, tp2, fee_bps=4, slip_bps=1)
    assert plan["loss_usdt"] == 3.30
    assert plan["stop_net_usdt"] == -3.30
    assert plan["breakeven"] == breakeven
    assert plan["rr1_net"] == 1.27
    assert plan["rr2_net"] == 2.18


def test_plan_includes_costs_at_entry_and_preserves_profits_at_a_favorable_stop():
    at_entry = evaluate(100, 3, 1, 100_000, 100_000, 101_500, 102_500)
    assert at_entry["loss_usdt"] == 0.30
    assert at_entry["rr1_net"] is None
    lock_in = evaluate(100, 3, -1, 100_000, 99_500, 98_500, 97_500)
    assert lock_in["loss_usdt"] == 0
    assert lock_in["stop_net_usdt"] == 1.20
    assert lock_in["rr1_net"] is None


@pytest.fixture
def live_engine(tmp_path, monkeypatch):
    now = 1_800_000_000_000
    monkeypatch.setattr(engine_module, "now_ms", lambda: now)
    cfg = Settings(mode="binance", db_path=tmp_path / "market.sqlite", fee_bps=4, slippage_bps=1)
    engine = Engine(cfg)
    engine.on_trade(now - 1_000, 100_000, 0.01, False)
    engine.signals["15m"] = {"bias": "alcista", "atr": 400, "stop": 99_000}
    return engine, now


def test_plan_estimates_funding_only_from_recent_mark_data(live_engine):
    engine, now = live_engine
    engine.on_mark(now - 1_000, 101_000, 100_000, 0.001, now + 61_000)
    long = engine.plan(100, 3, "long")
    short = engine.plan(100, 3, "short")
    assert long["funding_estimate"] == {
        "next_t": now + 61_000, "minutes": 2, "rate": 0.001, "cash_flow_usdt": -0.30,
    }
    assert short["funding_estimate"]["cash_flow_usdt"] == 0.30
    assert long["gain1_usdt"] == 4.20
    assert any("pagarías 0.1000% del nocional" in note for note in long["warnings"])

    engine.funding["t"] = now - 10_000
    assert engine.plan(100, 3, "long")["funding_estimate"] is None


def test_mark_updates_do_not_validate_a_stale_trade(live_engine):
    engine, now = live_engine
    engine.on_trade(now - 30_000, 100_000, 0.01, False)
    engine.on_mark(now, 101_000, 100_000, 0.001, now + 61_000)
    state = engine.feed("binance_mercado")
    state.connected = True
    state.last_ms = now
    result = engine.plan(100, 3, "long")
    assert result["ok"] is False
    assert "precio negociado está desactualizado" in result["msg"]
