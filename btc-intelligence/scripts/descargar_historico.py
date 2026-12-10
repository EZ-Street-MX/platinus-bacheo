"""Descarga klines 1m USD-M de data.binance.vision a data/hist/klines/1m (caché de research) y corre research.

Uso (en tu PC):  python scripts/descargar_historico.py --meses 12 [--symbol BTCUSDT] [--no-research]
Luego:           python -m btcintel.research --months 2026-01 ... (el script imprime el comando)
Solo stdlib. Datos públicos oficiales, sin claves.
"""
from __future__ import annotations

import argparse
import csv
import io
import sys
import urllib.error
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

VISION = "https://data.binance.vision/data/futures/um/monthly/klines"
DEST = Path(__file__).resolve().parents[1] / "data" / "hist" / "klines" / "1m"


def ultimos_meses(n: int, hoy: date | None = None) -> list[str]:
    """Últimos n meses COMPLETOS (excluye el mes en curso), en orden cronológico, 'YYYY-MM'."""
    hoy = hoy or date.today()
    y, m = hoy.year, hoy.month
    out = []
    for _ in range(n):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        out.append(f"{y:04d}-{m:02d}")
    return out[::-1]


def parsear_zip(data: bytes) -> list[tuple[int, float, float, float, float, float]]:
    """(t_open_ms, o, h, l, c, vol) desde el zip de klines; salta cabecera."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        with z.open(z.namelist()[0]) as fh:
            return [(int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]))
                    for r in csv.reader(io.TextIOWrapper(fh)) if r and r[0][:1].isdigit()]


def bajar(symbol: str, mes: str) -> Path | None:
    f = f"{symbol}-1m-{mes}.zip"
    dest = DEST / f
    if dest.exists():
        return dest
    DEST.mkdir(parents=True, exist_ok=True)
    try:
        with urllib.request.urlopen(f"{VISION}/{symbol}/1m/{f}", timeout=180) as r:
            data = r.read()
    except urllib.error.HTTPError as e:
        print(f"{mes}: HTTP {e.code}", file=sys.stderr)
        return None
    parsear_zip(data)  # valida
    dest.write_bytes(data)
    return dest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--meses", type=int, default=12)
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--no-research", action="store_true")
    a = ap.parse_args(argv)
    ok = [m for m in ultimos_meses(a.meses) if bajar(a.symbol, m)]
    print(f"{len(ok)}/{a.meses} meses en {DEST}")
    if not ok:
        return 1
    cmd = f"python -m btcintel.research --months {' '.join(ok)}"
    print(cmd)
    if not a.no_research:
        from btcintel.research.cli import main as run
        run(["--months", *ok])
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    raise SystemExit(main())
