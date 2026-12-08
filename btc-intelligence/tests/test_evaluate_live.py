import pytest

from btcintel.config import Settings
from btcintel.engine import Engine
from btcintel.evaluate_live import evaluate
from btcintel.storage import Store


def add_signal(store, timestamp, evidence):
    store.add("signals", (timestamp, "30s", "alcista", 0.4, 40, "anticipacion",
                          100.0, 99.0, 99.0, evidence))
    store.flush()


def test_report_aligns_detector_direction_and_excludes_overlap_and_gaps(tmp_path):
    store = Store(tmp_path / "recording #1.sqlite", "binance")
    for t, evidence in [(1_000, "flow-,flow-,context0"), (2_000, "flow+"),
                        (31_000, "flow-,flow+"), (61_000, "flow-"), (91_000, "flow-")]:
        add_signal(store, t, evidence)
    store.update_signal_outcomes("30s", 30_000, 91_000,
                                 lambda t0, _: (98, 101, 96) if t0 < 61_000 else None)

    report = evaluate(store.path, phase="anticipacion")
    assert report["coverage"]["30s"] == {
        "labeled": 3, "pending": 1, "unavailable": 1, "conflicting_detector_rows": 1,
    }
    detector, = report["detectors"]
    assert detector["detector"] == "flow"
    assert detector["n"] == detector["wins"] == detector["overlap_skipped"] == 1
    assert detector["mean_return_bps"] == pytest.approx(200)
    assert detector["mean_mfe_bps"] == pytest.approx(400)
    assert detector["mean_mae_bps"] == pytest.approx(-100)
    assert evaluate(store.path, phase="en_curso")["detectors"] == []


def test_report_rejects_synthetic_data(tmp_path):
    store = Store(tmp_path / "sim.sqlite", "sim")
    with pytest.raises(ValueError, match="mercado real"):
        evaluate(store.path)


def test_engine_labels_only_covered_windows_from_current_run(tmp_path, monkeypatch):
    monkeypatch.setenv("BTCI_DB", str(tmp_path / "real.sqlite"))
    monkeypatch.setenv("BTCI_MODE", "binance")
    engine = Engine(Settings())
    engine.started_ms = 1_000
    for t in (0, 1_000, 10_000):
        add_signal(engine.store, t, "flow+")
    engine.outcome_prices.extend((t, 100 + (t - 1_000) / 1_000)
                                 for t in range(1_000, 32_000, 1_000))
    engine._label_outcomes(40_000)
    returns = engine.store.db.execute("SELECT fwd_ret FROM signals ORDER BY t").fetchall()
    assert returns == [(None,), (pytest.approx(0.30),), (-999.0,)]
