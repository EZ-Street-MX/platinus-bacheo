"""El libro simulado no debe crecer sin límite si el precio se aleja (fuga hallada en prueba larga)."""
from btcintel.config import Settings
from btcintel.engine import Engine
from btcintel.feeds.sim import SimFeed


def test_sim_book_bounded(tmp_path, monkeypatch):
    monkeypatch.setenv("BTCI_MODE", "sim")
    cfg = Settings()
    cfg.db_path = tmp_path / "t.sqlite"
    e = Engine(cfg)
    f = SimFeed(e, seed=1)
    e.book.load_snapshot(f._book_snapshot())
    f.u = e.book.last_u
    sizes = []
    for i in range(6000):
        f.px *= 1.0003 if i < 3000 else 0.9997   # deriva fuerte: sube y baja cientos de dólares
        e.book.apply(f._book_update(i * 100))
        sizes.append(len(e.book.bids) + len(e.book.asks))
    assert max(sizes) < 2200, max(sizes)
