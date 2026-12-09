"""Pruebas de LÓGICA del backtest de la regla completa del asistente. Los datos sintéticos no prueban ventaja real."""
import functools
import math
import random

import pytest

from btcintel.backtest.__main__ import synthetic
from btcintel.backtest.assistant_bt import report, simulate as _simulate
from btcintel.bars import Bar
from btcintel.config import Settings

# Estas pruebas se escribieron para el estilo intradía; el predeterminado ahora es "swing" (cambio de valores por defecto).
simulate = functools.partial(_simulate, estilo="intradia", frecuencia="conservador")
T0 = 1_699_999_800_000   # múltiplo de 5 min


def trend(n, seed=3, reg=480, drift=1.5e-4, noise=8e-4, flow=0.1):
    """Ventaja plantada: regímenes de 8 h con deriva persistente y flujo agresivo en el mismo sentido."""
    r = random.Random(seed)
    px, out, d = 100_000.0, [], 1
    for i in range(n):
        if i % reg == 0:
            d = r.choice((-1, 1))
        o = px
        px *= math.exp(d * drift + r.gauss(0, noise))
        v = abs(r.gauss(50, 10))
        out.append(Bar(T0 + i * 60_000, o, max(o, px) * 1.0002, min(o, px) * 0.9998, px, v,
                       v * (0.5 + d * flow * r.uniform(0.5, 1)), 100))
    return out


@pytest.fixture(scope="module")
def planted():
    bars = trend(5000)
    tr, meta = simulate(bars, workers=1)
    return bars, tr, meta


def test_no_future_information(planted):
    bars, full, _ = planted
    cut = 3500
    part, _ = simulate(bars[:cut], workers=1)
    lim = bars[cut - 2].t
    a = [x for x in full if x.t_out < lim]
    b = [x for x in part if x.t_out < lim]
    assert len(a) >= 10 and a == b


def test_planted_edge_wins(planted):
    _, tr, meta = planted
    r = report(tr, meta)
    assert r["fuera_de_muestra"]["n"] >= 30
    assert r["fuera_de_muestra"]["neto_medio_bps"] > 0
    assert r["comparacion"]["p_valor_vs_aleatorio"] < 0.05
    assert len(r["bloques"]) == 6 and sum(r["resumen"]["motivos_salida"].values()) == r["resumen"]["recomendaciones"]


def test_random_walk_has_no_edge():
    tr, meta = simulate(synthetic(12_000))
    r = report(tr, meta)
    assert r["fuera_de_muestra"]["n"] >= 20
    assert not (r["comparacion"]["p_valor_vs_aleatorio"] < 0.05 and r["fuera_de_muestra"]["neto_medio_bps"] > 0)


# ---------- ejecución con señales fijas (aísla la lógica de stop/objetivos/costos) ----------
def S(score, price=100_000.0):
    return {"score": score, "bias": "alcista", "intensity": int(score * 100), "phase": "formandose", "stop": price - 400,
            "atr": 300.0, "moved_atr": 0.5, "pro": [], "contra": [], "context": [], "levels": {"supports": [], "resistances": []}}


def bullish(_T):
    return {h: S(0.6) for h in ("1m", "5m", "15m", "1h")}


def flat_with(test_bar, n=40):
    """Velas planas en 100 000; la decisión ocurre al cierre de la vela 4 y la vela 5 es la de prueba."""
    out = [Bar(T0 + i * 60_000, 100_000.0, 100_000.0, 100_000.0, 100_000.0, 10.0, 5.0, 1) for i in range(n)]
    o, h, l, c = test_bar
    out[5] = Bar(T0 + 5 * 60_000, o, h, l, c, 10.0, 5.0, 1)
    return out


def first(bars, cfg=None):
    """Plan del Advisor con estas señales: entrada 100 000, stop 99 600, objetivo 1 100 600, objetivo 2 101 000."""
    tr, _ = simulate(bars, cfg or Settings(), signals_fn=bullish)
    return tr[0]


def test_entry_at_next_open_and_target():
    t = first(flat_with((100_000.0, 101_100.0, 99_900.0, 100_900.0)))
    assert t.t_signal == T0 + 5 * 60_000 and t.t_in == T0 + 5 * 60_000 and t.entry == 100_000.0
    assert t.why == "objetivo 2" and t.exit == 101_000.0


def test_stop_and_target_same_bar_counts_stop():
    t = first(flat_with((100_000.0, 101_100.0, 99_500.0, 100_000.0)))
    assert t.why == "stop" and t.exit == 99_600.0 and t.gross < 0


def test_gap_through_stop_fills_at_open():
    t = first(flat_with((99_000.0, 99_100.0, 98_900.0, 99_000.0)))
    assert t.why == "stop" and t.exit == 99_000.0


def test_tp1_then_back_to_entry_is_breakeven_stop():
    t = first(flat_with((100_000.0, 100_700.0, 99_800.0, 100_200.0)))
    assert t.why == "stop" and t.exit == 100_000.0 and abs(t.gross) < 1e-12


def test_costs_applied():
    bars = flat_with((100_000.0, 101_100.0, 99_900.0, 100_900.0))
    t0 = first(bars, Settings(fee_bps=0.0, slippage_bps=0.0))
    t1 = first(bars, Settings(fee_bps=4.0, slippage_bps=1.0))
    assert t0.net == pytest.approx(t0.gross) and t0.gross == pytest.approx(0.01)
    assert t1.net == pytest.approx(t1.gross - 2 * (4.0 + 1.0) / 1e4)
