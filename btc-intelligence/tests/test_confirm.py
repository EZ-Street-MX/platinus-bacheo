from dataclasses import replace

from btcintel.bars import Bar
from btcintel.research.confirm import V4, available_months, max_dd_r
from btcintel.research.harness import Market, limit_fill

T0 = 1_700_000_000_000 - 1_700_000_000_000 % 86_400_000


def _m(rows):
    return Market([Bar(T0 + k * 60_000, o, h, l, c, 1.0, 0.5) for k, (o, h, l, c) in enumerate(rows)])


def test_trade_through_un_tick():
    rows = [(100.0,) * 4] * 30
    rows[10] = (100, 100, 99.0, 99.5)          # toca el límite 99.0 sin cruzarlo
    rows[20] = (100, 100, 98.9, 99.5)          # cruza 1 tick (0.1)
    m = _m(rows)
    assert limit_fill(m, T0, 1, 99.0, 15) is None              # solo toca en 10: sin fill; en 20 cruza
    assert limit_fill(m, T0, 1, 99.0, 30) == 20
    assert limit_fill(m, T0, 1, 99.0, 30, tick=0.1) == 20
    assert limit_fill(m, T0, 1, 99.0, 15, tick=0.1) is None   # expira antes
    assert limit_fill(m, T0, 1, 98.95, 30, tick=0.1) is None  # 98.9 no cruza 98.85
    rows[20] = (100, 100.2, 100, 100)
    rows[12] = (100, 99.9, 99.9, 99.9)
    assert limit_fill(_m(rows), T0, -1, 100.0, 30, tick=0.1) == 20   # short: high >= 100.1


def test_default_tick_cero_igual_que_antes():
    rows = [(100.0,) * 4] * 30
    rows[5] = (100, 100, 99.0, 99.5)
    m = _m(rows)
    assert limit_fill(m, T0, 1, 99.0, 30) is None and limit_fill(m, T0, 1, 99.5, 30) == 5
    assert replace(V4, tick=0.1).tick == 0.1 and V4.tick == 0.0


def test_max_dd_y_meses(tmp_path):
    assert max_dd_r([1, -2, -1, 3]) == 3 and max_dd_r([]) == 0
    for n in ("BTCUSDT-1m-2024-02.zip", "BTCUSDT-1m-2024-01.zip", "ETHUSDT-1m-2024-03.zip"):
        (tmp_path / n).write_bytes(b"")
    assert available_months("BTCUSDT", tmp_path) == ["2024-01", "2024-02"]
