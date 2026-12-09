"""Delta REAL por minuto desde aggTrades diarios USD-M de data.binance.vision (sin claves).

Por día: baja el zip a un temporal, verifica .CHECKSUM (sha256), procesa en streaming (sin descomprimir a disco),
borra el zip, y al completar el mes guarda data/hist/delta_1m/YYYY-MM.npz con columnas por minuto:
t (ms apertura), buy_vol, sell_vol, delta, n_trades, vwap (is_buyer_maker=true => venta agresora).
Parciales por día en data/hist/delta_1m/_dias/ para reanudar. Footprint por bucket: omitido (no cabe en npz denso).
Uso: python scripts/descargar_aggtrades.py --meses 2026-11 2026-10 2026-09   |   --ultimos 12
"""
from __future__ import annotations

import argparse
import calendar
import csv
import hashlib
import io
import shutil
import sys
import urllib.error
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

import numpy as np

VISION = "https://data.binance.vision/data/futures/um/daily/aggTrades"
DEST = Path(__file__).resolve().parents[1] / "data" / "hist" / "delta_1m"
MIN_LIBRE_GB = 5.0
COLS = ("t", "buy_vol", "sell_vol", "delta", "n_trades", "vwap")


def agregar_filas(rows, dia_ms: int, n_min: int = 1440):
    """rows: iterable de filas aggTrades (id, price, qty, first, last, time, is_buyer_maker). Devuelve dict de arrays por minuto."""
    buy = np.zeros(n_min); sell = np.zeros(n_min); n = np.zeros(n_min, dtype=np.int64); pv = np.zeros(n_min)
    for r in rows:
        if not r or not r[0][:1].isdigit():
            continue
        t = int(r[5])
        i = (t - dia_ms) // 60000
        if not 0 <= i < n_min:
            continue
        p, q = float(r[1]), float(r[2])
        if r[6].strip().lower() == "true":
            sell[i] += q
        else:
            buy[i] += q
        n[i] += 1
        pv[i] += p * q
    vol = buy + sell
    vwap = np.where(vol > 0, pv / np.where(vol > 0, vol, 1), np.nan)
    return {"t": dia_ms + np.arange(n_min, dtype=np.int64) * 60000, "buy_vol": buy, "sell_vol": sell,
            "delta": buy - sell, "n_trades": n, "vwap": vwap}


def procesar_zip(path: Path, dia_ms: int) -> dict:
    with zipfile.ZipFile(path) as z, z.open(z.namelist()[0]) as fh:
        return agregar_filas(csv.reader(io.TextIOWrapper(fh)), dia_ms)


def dia_a_ms(d: date) -> int:
    return calendar.timegm(d.timetuple()) * 1000


def _bajar(url: str, dest: Path) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=180) as r, dest.open("wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
        return True
    except urllib.error.HTTPError as e:
        print(f"{url}: HTTP {e.code}", file=sys.stderr)
        return False


def verificar_checksum(zpath: Path, texto: str) -> bool:
    esperado = texto.split()[0].lower()
    h = hashlib.sha256()
    with zpath.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest() == esperado


def procesar_dia(symbol: str, d: date, tmp: Path) -> dict | None:
    f = f"{symbol}-aggTrades-{d.isoformat()}.zip"
    z = tmp / f
    try:
        if not _bajar(f"{VISION}/{symbol}/{f}", z):
            return None
        with urllib.request.urlopen(f"{VISION}/{symbol}/{f}.CHECKSUM", timeout=60) as r:
            if not verificar_checksum(z, r.read().decode()):
                print(f"{d}: CHECKSUM no coincide", file=sys.stderr)
                return None
        return procesar_zip(z, dia_a_ms(d))
    finally:
        z.unlink(missing_ok=True)


def procesar_mes(symbol: str, mes: str, dest: Path = DEST) -> bool:
    y, m = map(int, mes.split("-"))
    nd = calendar.monthrange(y, m)[1]
    if date(y, m, nd) >= date.today():
        print(f"{mes}: mes incompleto, se omite", file=sys.stderr)
        return False
    out = dest / f"{mes}.npz"
    if out.exists():
        return True
    parc = dest / "_dias"; parc.mkdir(parents=True, exist_ok=True)
    tmp = dest / "_tmp"; tmp.mkdir(exist_ok=True)
    dias = []
    for k in range(1, nd + 1):
        d = date(y, m, k)
        pf = parc / f"{d.isoformat()}.npz"
        if pf.exists():
            dias.append(dict(np.load(pf))); continue
        libre = shutil.disk_usage(dest).free / 1e9
        if libre < MIN_LIBRE_GB:
            print(f"Disco insuficiente ({libre:.1f} GB libres)", file=sys.stderr)
            return False
        r = procesar_dia(symbol, d, tmp)
        if r is None:
            print(f"{mes}: falta {d}, mes no guardado", file=sys.stderr)
            return False
        np.savez_compressed(pf, **r)
        dias.append(r)
        print(f"{d} ok trades={int(r['n_trades'].sum())}", flush=True)
    np.savez_compressed(out, **{c: np.concatenate([x[c] for x in dias]) for c in COLS})
    for p in parc.glob(f"{mes}-*.npz"):
        p.unlink()
    return True


def ultimos_meses(n: int, hoy: date | None = None) -> list[str]:
    hoy = hoy or date.today()
    y, m = hoy.year, hoy.month
    out = []
    for _ in range(n):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        out.append(f"{y:04d}-{m:02d}")
    return out  # más reciente primero


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--meses", nargs="*")
    ap.add_argument("--ultimos", type=int, default=0)
    ap.add_argument("--symbol", default="BTCUSDT")
    a = ap.parse_args(argv)
    meses = a.meses or ultimos_meses(a.ultimos or 3)
    ok = [mes for mes in meses if procesar_mes(a.symbol, mes)]
    print(f"{len(ok)}/{len(meses)} meses en {DEST}: {ok}")
    return 0 if len(ok) == len(meses) else 1


if __name__ == "__main__":
    raise SystemExit(main())
