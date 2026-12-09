"""Descarga fundingRate (mensual) y metrics (diario, 5 min) USD-M de data.binance.vision a data/hist/posicionamiento/.

Uso:  python3 scripts/descargar_metrics.py [--symbols BTCUSDT ETHUSDT] [--desde 2020-12-01]
Verifica el CHECKSUM (sha256) de cada zip, guarda compacto (npz por símbolo) y borra los zips. Solo stdlib + numpy.
Datos públicos oficiales, sin claves. Salida: <SYM>_funding.npz (t_ms, rate) y <SYM>_metrics.npz (t_ms, oi, oi_usd,
top_cnt, top_sum, acct_ls, taker).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import sys
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np

BASE = "https://data.binance.vision/data/futures/um"
DEST = Path(__file__).resolve().parents[1] / "data" / "hist" / "posicionamiento"
MCOLS = ["sum_open_interest", "sum_open_interest_value", "count_toptrader_long_short_ratio",
         "sum_toptrader_long_short_ratio", "count_long_short_ratio", "sum_taker_long_short_vol_ratio"]


def verificar(data: bytes, checksum_txt: str) -> bool:
    """El CHECKSUM de Binance es '<sha256>  <archivo>'."""
    return hashlib.sha256(data).hexdigest() == checksum_txt.split()[0].lower()


def _get(url: str) -> bytes | None:
    for _ in range(3):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
        except OSError:
            pass
    raise RuntimeError(f"fallo de red: {url}")


def bajar_zip(url: str) -> bytes | None:
    """Descarga + verifica checksum; None si no existe; ValueError si el checksum no coincide."""
    data = _get(url)
    if data is None:
        return None
    ck = _get(url + ".CHECKSUM")
    if ck is None or not verificar(data, ck.decode()):
        raise ValueError(f"CHECKSUM inválido: {url}")
    return data


def _csv(data: bytes):
    with zipfile.ZipFile(io.BytesIO(data)) as z, z.open(z.namelist()[0]) as fh:
        rows = list(csv.reader(io.TextIOWrapper(fh)))
    return rows[0], rows[1:]


def parse_funding(data: bytes) -> np.ndarray:
    """(n,2): t_ms, rate."""
    _, rows = _csv(data)
    return np.array([(int(r[0]), float(r[2])) for r in rows if r and r[0][:1].isdigit()], dtype=float).reshape(-1, 2)


def parse_metrics(data: bytes) -> np.ndarray:
    """(n,7): t_ms (UTC) + 6 columnas de MCOLS. Filas incompletas se omiten."""
    head, rows = _csv(data)
    ix = [head.index(c) for c in MCOLS]
    out = []
    for r in rows:
        try:
            t = datetime.strptime(r[0], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
            out.append([int(t.timestamp() * 1000)] + [float(r[i]) for i in ix])
        except (ValueError, IndexError):
            continue
    return np.array(out, dtype=float).reshape(-1, 7)


def meses(desde: date, hasta: date) -> list[str]:
    out, y, m = [], desde.year, desde.month
    while (y, m) <= (hasta.year, hasta.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT"])
    ap.add_argument("--desde", default="2020-12-01")
    a = ap.parse_args(argv)
    d0 = date.fromisoformat(a.desde)
    hoy = date.today()
    DEST.mkdir(parents=True, exist_ok=True)
    for sym in a.symbols:
        fm = [f"{BASE}/monthly/fundingRate/{sym}/{sym}-fundingRate-{m}.zip" for m in meses(d0, hoy)]
        with ThreadPoolExecutor(8) as ex:
            fr = [parse_funding(z) for z in ex.map(bajar_zip, fm) if z]
        f = np.concatenate(fr)
        f = f[np.argsort(f[:, 0])]
        np.savez_compressed(DEST / f"{sym}_funding.npz", t=f[:, 0].astype(np.int64), rate=f[:, 1])
        dias = [d0 + timedelta(i) for i in range((hoy - d0).days + 1)]
        urls = [f"{BASE}/daily/metrics/{sym}/{sym}-metrics-{d.isoformat()}.zip" for d in dias]
        with ThreadPoolExecutor(16) as ex:
            ms = [parse_metrics(z) for z in ex.map(bajar_zip, urls) if z]
        m = np.concatenate(ms)
        m = m[np.argsort(m[:, 0])]
        np.savez_compressed(DEST / f"{sym}_metrics.npz", t=m[:, 0].astype(np.int64), oi=m[:, 1], oi_usd=m[:, 2],
                            top_cnt=m[:, 3], top_sum=m[:, 4], acct_ls=m[:, 5], taker=m[:, 6])
        print(f"{sym}: funding {len(f)} filas, metrics {len(m)} filas ({len(ms)}/{len(dias)} días) -> {DEST}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
