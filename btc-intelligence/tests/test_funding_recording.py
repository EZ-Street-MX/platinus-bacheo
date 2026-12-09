from contextlib import closing

import pytest

from btcintel.config import Settings
from btcintel.engine import Engine


@pytest.fixture
def engine(tmp_path):
    engine = Engine(Settings(mode="binance", db_path=tmp_path / "funding.sqlite"))
    with closing(engine.store.db):
        yield engine


def test_funding_persists_each_minute_when_marks_arrive_each_second(engine):
    start = 1_700_000_000_000
    next_funding = start + 28_800_000
    for second in range(122):
        engine.on_mark(start + second * 1_000, 100_000 + second, 100_000, 0.0001, next_funding)

    engine.store.flush()
    rows = engine.store.db.execute("SELECT t, mark, idx, rate, next_t FROM funding ORDER BY t").fetchall()
    assert rows == [
        (start + second * 1_000, 100_000 + second, 100_000, 0.0001, next_funding)
        for second in (0, 60, 120)
    ]
    assert engine.funding == {
        "t": start + 121_000, "mark": 100_121, "index": 100_000, "rate": 0.0001, "next_t": next_funding,
    }


def test_funding_ignores_delayed_events_without_filling_gaps(engine):
    start = 1_700_000_000_000
    resumed = start + 310_000
    next_funding = start + 28_800_000
    engine.on_mark(start, 100_000, 100_000, 0.0001, next_funding)
    engine.on_mark(resumed, 100_200, 100_100, 0.0002, next_funding)
    engine.on_mark(resumed - 120_000, 100_100, 100_050, 0.0001, next_funding)
    assert engine.funding["t"] == resumed
    assert engine.funding["rate"] == 0.0002
    engine.on_mark(resumed + 1_000, 100_300, 100_200, 0.0003, next_funding)

    engine.store.flush()
    rows = engine.store.db.execute("SELECT t, mark FROM funding ORDER BY t").fetchall()
    assert rows == [(start, 100_000), (resumed, 100_200)]
    assert engine.funding["t"] == resumed + 1_000
    assert engine.funding["rate"] == 0.0003
