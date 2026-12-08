"""Descarga y caché de históricos públicos de Binance (data.binance.vision y REST). Sin claves.

- klines USD-M (1m, 5m, 15m...): incluyen volumen comprador agresivo => CVD exacto por vela.
- aggTrades USD-M diarios: permiten construir velas de 5 s / 15 s para los horizontes 30 s y 1 min.
El libro de órdenes histórico completo NO es gratuito: se graba en vivo desde el arranque (tabla book_snap).
"""
from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

import httpx

from ..bars import Bar, BarSeries, kline_to_bar
from ..config import ROOT

VISION = "https://data.binance.vision/data/futures/um"
CACHE = ROOT / "data" / "hist"


def _get(url: str, dest: Path) -> Path | None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        return dest
    with httpx.Client(timeout=120, follow_redirects=True) as c:
        r = c.get(url)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        dest.write_bytes(r.content)
    return dest


def _rows(zpath: Path):
    with zipfile.ZipFile(zpath) as z:
        name = z.namelist()[0]
        with z.open(name) as fh:
            for row in csv.reader(io.TextIOWrapper(fh)):
                if row and row[0][:1].isdigit():   # salta cabecera si existe
                    yield row


def load_klines(symbol: str, interval: str, months: list[str]) -> list[Bar]:
    """months: ['2026-09', '2026-10', ...] (archivos mensuales)."""
    bars: list[Bar] = []
    for m in months:
        f = f"{symbol}-{interval}-{m}.zip"
        p = _get(f"{VISION}/monthly/klines/{symbol}/{interval}/{f}", CACHE / "klines" / interval / f)
        if p is None:
            raise FileNotFoundError(f"No existe {f} en data.binance.vision (¿mes aún no publicado?)")
        bars += [kline_to_bar(r) for r in _rows(p)]
    bars.sort(key=lambda b: b.t)
    return bars


def load_aggtrade_bars(symbol: str, days: list[str], tf_ms: int) -> list[Bar]:
    """Velas de tf_ms construidas desde aggTrades diarios (columnas: id, price, qty, first, last, time, is_buyer_maker)."""
    s = BarSeries(tf_ms, maxlen=10**8)
    for d in days:
        f = f"{symbol}-aggTrades-{d}.zip"
        p = _get(f"{VISION}/daily/aggTrades/{symbol}/{f}", CACHE / "aggTrades" / f)
        if p is None:
            raise FileNotFoundError(f)
        for r in _rows(p):
            s.add_trade(int(r[5]), float(r[1]), float(r[2]), r[6].strip().lower() == "true")
    return list(s.bars)


def load_csv_klines(path: Path) -> list[Bar]:
    """Klines desde un CSV/ZIP local con el formato de Binance (para usuarios que ya los descargaron)."""
    path = Path(path)
    rows = _rows(path) if path.suffix == ".zip" else (r for r in csv.reader(path.open()) if r and r[0][:1].isdigit())
    return sorted((kline_to_bar(r) for r in rows), key=lambda b: b.t)
