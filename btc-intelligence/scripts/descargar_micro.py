"""Descarga fuentes de microestructura NO usadas antes (docs/research/direccion_micro.md) desde data.binance.vision.

Fuentes (oficiales, gratuitas, sin claves; CHECKSUM sha256 verificado; zips no se guardan):
  bookdepth : futures/um/daily/bookDepth   -> por minuto, último snapshot (cada ~30 s) con ts < cierre del minuto; notional por nivel
              de profundidad acumulada (-5..-1, +1..+5 %; ±0.2 % solo desde 2025 aprox., no se usa). Antigüedad > 120 s -> NaN.
  premium   : futures/um/monthly/premiumIndexKlines 1m -> close (premium index = basis perp-índice).
  index     : futures/um/monthly/indexPriceKlines 1m   -> close (índice spot compuesto).
  spot      : spot/monthly/klines 1m                   -> close, volumen, taker_buy (timestamps en µs desde 2025 -> ms).
  aggsize   : futures/um/daily/aggTrades -> por minuto, notional comprador/vendedor agresor por TAMAÑO de orden taker
              (aggTrades consecutivos con mismo ms y lado = una orden). Cortes fijos: S < 10 k USD, M 10 k-100 k, L >= 100 k.
Caché: data/hist/micro/<fuente>/<SYM>-<YYYY-MM>.npz (mensual; parciales diarios en _dias/ para reanudar).
Uso: python3 scripts/descargar_micro.py --fuentes bookdepth premium index spot --desde 2023-01 --hasta 2026-11
     python3 scripts/descargar_micro.py --fuentes aggsize --desde 2025-12 --hasta 2026-11
Solo stdlib + numpy.
"""
from __future__ import annotations

import argparse
import calendar
import hashlib
import io
import sys
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np

BASE = "https://data.binance.vision/data"
DEST = Path(__file__).resolve().parents[1] / "data" / "hist" / "micro"
NIVELES = (-5.0, -4.0, -3.0, -2.0, -1.0, 1.0, 2.0, 3.0, 4.0, 5.0)
CORTES_USD = (10_000.0, 100_000.0)
MAX_EDAD_S = 120


def _get(url: str) -> bytes | None:
    for _ in range(3):
        try:
            with urllib.request.urlopen(url, timeout=300) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
        except OSError:
            pass
    raise RuntimeError(f"fallo de red: {url}")


def verificar(data: bytes, ck: str) -> bool:
    return hashlib.sha256(data).hexdigest() == ck.split()[0].lower()


def bajar(url: str) -> bytes | None:
    """Zip descomprimido (primer archivo) tras verificar CHECKSUM; None si 404."""
    data = _get(url)
    if data is None:
        return None
    ck = _get(url + ".CHECKSUM")
    if ck is None or not verificar(data, ck.decode()):
        raise ValueError(f"CHECKSUM inválido: {url}")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read(z.namelist()[0])


def _sin_cabecera(raw: bytes) -> bytes:
    return raw.split(b"\n", 1)[1] if raw[:1] and not raw[:1].isdigit() else raw


def dia_ms(d: date) -> int:
    return calendar.timegm(d.timetuple()) * 1000


# ---------- parsers (puros, testeables) ----------
def parse_bookdepth(raw: bytes, d0_ms: int) -> dict[str, np.ndarray]:
    """Por minuto del día: notional por nivel (columnas n_m5..n_p5) del último snapshot con ts < fin del minuto; NaN si > 120 s."""
    filas: dict[int, dict[float, float]] = {}
    for ln in raw.decode().splitlines():
        p = ln.split(",")
        if len(p) < 4 or not p[0][:1].isdigit():
            continue
        ts = int(np.datetime64(p[0].replace(" ", "T"), "s").astype(np.int64)) * 1000
        filas.setdefault(ts, {})[round(float(p[1]), 2)] = float(p[3])
    ts = np.array(sorted(filas), dtype=np.int64)
    out = {"t": d0_ms + np.arange(1440, dtype=np.int64) * 60_000}
    fin = out["t"] + 60_000
    k = np.searchsorted(ts, fin, side="left") - 1          # último snapshot con ts < fin
    ok = k >= 0
    edad = np.where(ok, fin - ts[np.maximum(k, 0)], 10**12)
    ok &= edad <= MAX_EDAD_S * 1000
    for lv in NIVELES:
        col = np.array([filas[int(x)].get(lv, np.nan) for x in ts]) if len(ts) else np.zeros(0)
        v = np.full(1440, np.nan)
        v[ok] = col[k[ok]]
        out[f"n_{'m' if lv < 0 else 'p'}{abs(int(lv))}"] = v
    return out


def parse_klines(raw: bytes, cols: tuple[int, ...]) -> np.ndarray:
    a = np.loadtxt(io.BytesIO(_sin_cabecera(raw)), delimiter=",", usecols=(0,) + cols, dtype=np.float64, ndmin=2)
    t = a[:, 0]
    a[:, 0] = np.where(t > 1e14, np.floor(t / 1000), t)   # spot 2025+: microsegundos
    return a


def parse_aggsize(raw: bytes, d0_ms: int) -> dict[str, np.ndarray]:
    """Notional por minuto y lado del agresor, por tamaño de la orden taker (aggTrades mismo ms + mismo lado = una orden)."""
    body = _sin_cabecera(raw)
    a = np.loadtxt(io.BytesIO(body), delimiter=",", usecols=(1, 2, 5), dtype=np.float64, ndmin=2)
    sell = np.array([ln.rstrip().endswith(b"true") for ln in body.split(b"\n") if ln.strip()], dtype=bool)
    if len(sell) != len(a):
        raise ValueError("filas inconsistentes en aggTrades")
    notional, t = a[:, 0] * a[:, 1], a[:, 2].astype(np.int64)
    nuevo = np.r_[True, (np.diff(t) != 0) | (np.diff(sell.astype(np.int8)) != 0)]
    gid = np.cumsum(nuevo) - 1
    g_not = np.bincount(gid, weights=notional)
    g_t, g_sell = t[nuevo], sell[nuevo]
    m = (g_t - d0_ms) // 60_000
    ok = (m >= 0) & (m < 1440)
    cls = np.digitize(g_not, CORTES_USD)                      # 0 S, 1 M, 2 L
    out = {"t": d0_ms + np.arange(1440, dtype=np.int64) * 60_000}
    for ci, nm in enumerate("SML"):
        for lado, es_sell in (("b", False), ("s", True)):
            sel = ok & (cls == ci) & (g_sell == es_sell)
            out[f"{lado}{nm}"] = np.bincount(m[sel], weights=g_not[sel], minlength=1440)[:1440]
    out["nL"] = np.bincount(m[ok & (cls == 2)], minlength=1440)[:1440].astype(np.float64)
    return out


# ---------- descarga ----------
def meses(desde: str, hasta: str) -> list[str]:
    y, m = map(int, desde.split("-"))
    y1, m1 = map(int, hasta.split("-"))
    out = []
    while (y, m) <= (y1, m1):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _mensual(fuente: str, sym: str, mes: str) -> Path | None:
    out = DEST / fuente / f"{sym}-{mes}.npz"
    if out.exists():
        return out
    url = {"premium": f"{BASE}/futures/um/monthly/premiumIndexKlines/{sym}/1m/{sym}-1m-{mes}.zip",
           "index": f"{BASE}/futures/um/monthly/indexPriceKlines/{sym}/1m/{sym}-1m-{mes}.zip",
           "spot": f"{BASE}/spot/monthly/klines/{sym}/1m/{sym}-1m-{mes}.zip"}[fuente]
    raw = bajar(url)
    if raw is None:
        print(f"{fuente} {mes}: 404", file=sys.stderr)
        return None
    if fuente == "spot":
        a = parse_klines(raw, (4, 5, 9))
        d = {"t": a[:, 0].astype(np.int64), "c": a[:, 1], "v": a[:, 2], "bv": a[:, 3]}
    else:
        a = parse_klines(raw, (4,))
        d = {"t": a[:, 0].astype(np.int64), "c": a[:, 1]}
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, **d)
    return out


def _diario(fuente: str, sym: str, mes: str, hilos: int) -> Path | None:
    out = DEST / fuente / f"{sym}-{mes}.npz"
    if out.exists():
        return out
    y, m = map(int, mes.split("-"))
    dias = [date(y, m, k) for k in range(1, calendar.monthrange(y, m)[1] + 1)]
    parc = DEST / fuente / "_dias"
    parc.mkdir(parents=True, exist_ok=True)
    tipo = {"bookdepth": "bookDepth", "aggsize": "aggTrades"}[fuente]

    def uno(d: date):
        pf = parc / f"{sym}-{d.isoformat()}.npz"
        if pf.exists():
            return dict(np.load(pf))
        raw = bajar(f"{BASE}/futures/um/daily/{tipo}/{sym}/{sym}-{tipo}-{d.isoformat()}.zip")
        if raw is None:
            print(f"{fuente} {d}: 404 (día faltante -> NaN)", file=sys.stderr)
            return None
        r = parse_bookdepth(raw, dia_ms(d)) if fuente == "bookdepth" else parse_aggsize(raw, dia_ms(d))
        np.savez_compressed(pf, **r)
        return r

    with ThreadPoolExecutor(hilos) as ex:
        res = list(ex.map(uno, dias))
    keys = next((list(r) for r in res if r is not None), None)
    if keys is None:
        return None
    partes = []
    for d, r in zip(dias, res):
        if r is None:   # día faltante: minutos con NaN (no se inventa)
            r = {k: (dia_ms(d) + np.arange(1440, dtype=np.int64) * 60_000 if k == "t" else np.full(1440, np.nan)) for k in keys}
        partes.append(r)
    np.savez_compressed(out, **{k: np.concatenate([p[k] for p in partes]) for k in keys})
    for d in dias:
        (parc / f"{sym}-{d.isoformat()}.npz").unlink(missing_ok=True)
    print(f"{fuente} {sym} {mes} ok", flush=True)
    return out


def cargar(fuente: str, sym: str, mlist: list[str], dest: Path = DEST) -> dict[str, np.ndarray] | None:
    """Concatena los meses disponibles de una fuente (orden temporal). None si no hay ninguno."""
    ps = [dest / fuente / f"{sym}-{m}.npz" for m in mlist]
    ps = [p for p in ps if p.exists()]
    if not ps:
        return None
    zs = [dict(np.load(p)) for p in ps]
    return {k: np.concatenate([z[k] for z in zs]) for k in zs[0]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fuentes", nargs="+", default=["bookdepth", "premium", "index", "spot"])
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--desde", default="2023-01")
    ap.add_argument("--hasta", default="2026-11")
    ap.add_argument("--hilos", type=int, default=8)
    a = ap.parse_args(argv)
    ok = True
    for f in a.fuentes:
        for mes in meses(a.desde, a.hasta):
            p = _diario(f, a.symbol, mes, a.hilos) if f in ("bookdepth", "aggsize") else _mensual(f, a.symbol, mes)
            ok &= p is not None
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
