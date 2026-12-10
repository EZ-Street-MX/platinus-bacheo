"""Sesgo de posicionamiento (funding, OI, top traders). Diseño pre-registrado en docs/research/posicionamiento.md.

Datos: scripts/descargar_metrics.py -> data/hist/posicionamiento/. Uso: python -m btcintel.research.positioning
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import numpy as np

from ..backtest.data import CACHE

DIR = CACHE / "posicionamiento"
DAY = 86_400_000
FEE_SIDE = 0.0005
LOOKBACK = 90
MIN_OBS = 60
ALPHA = 0.05 / 6
HORIZONS = (24, 72)


def daily_opens(symbol: str, klines_dir: Path | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Open de la vela 1m de las 00:00 UTC de cada día (t_ms, precio), desde los zips mensuales de klines 1m."""
    import csv
    d = klines_dir or CACHE / "klines" / "1m"
    ts, px = [], []
    for p in sorted(d.glob(f"{symbol}-1m-*.zip")):
        with zipfile.ZipFile(p) as z, z.open(z.namelist()[0]) as fh:
            for r in csv.reader(io.TextIOWrapper(fh)):
                if r and r[0][:1].isdigit() and int(r[0]) % DAY == 0:
                    ts.append(int(r[0]))
                    px.append(float(r[1]))
    return np.array(ts, dtype=np.int64), np.array(px)


def last_before(t_series: np.ndarray, v: np.ndarray, t: np.ndarray, max_age_ms: int = 6 * 3600_000) -> np.ndarray:
    """Valor de la última observación con t_series <= t (NaN si no hay o es más vieja que max_age_ms)."""
    i = np.searchsorted(t_series, t, side="right") - 1
    ok = i >= 0
    ii = np.where(ok, i, 0)
    ok &= (t - t_series[ii]) <= max_age_ms
    return np.where(ok, v[ii], np.nan)


def rolling_prev_stat(x: np.ndarray, n: int = LOOKBACK, kind: str = "z") -> np.ndarray:
    """Para cada i, z-score o percentil de x[i] contra x[i-n:i] (solo PASADO, excluye i). NaN si < MIN_OBS válidos."""
    out = np.full(len(x), np.nan)
    for i in range(len(x)):
        if np.isnan(x[i]):
            continue
        w = x[max(0, i - n):i]
        w = w[~np.isnan(w)]
        if len(w) < MIN_OBS:
            continue
        if kind == "z":
            s = w.std()
            out[i] = (x[i] - w.mean()) / s if s > 0 else np.nan
        else:
            out[i] = float((w < x[i]).mean())
    return out


def build_signals(t: np.ndarray, px: np.ndarray, funding: tuple[np.ndarray, np.ndarray], metrics: dict) -> dict[str, np.ndarray]:
    """Posición (-1/0/+1) por día t (ms, 00:00 UTC) para S1, S2, S3. Solo usa información con timestamp <= t."""
    ft, fr = funding
    # S1: serie de funding de 8 h -> z contra las 90 obs previas (la propia obs se compara con las previas)
    fz = rolling_prev_stat(fr, kind="z")
    z_at_t = last_before(ft, fz, t, 9 * 3600_000)
    s1 = np.where(z_at_t >= 2, -1, np.where(z_at_t <= -2, 1, 0)).astype(int)
    s1 = np.where(np.isnan(z_at_t), 0, s1)
    mt = metrics["t"]
    snap = t - 5 * 60_000
    oi_now = last_before(mt, metrics["oi"], snap, 30 * 60_000)
    oi_prev = last_before(mt, metrics["oi"], snap - DAY, 30 * 60_000)
    oi_now, oi_prev = np.where(oi_now > 0, oi_now, np.nan), np.where(oi_prev > 0, oi_prev, np.nan)  # 0 = fila corrupta
    doi = oi_now / oi_prev - 1
    pct_doi = rolling_prev_stat(doi, kind="pct")
    ret24 = np.full(len(t), np.nan)
    idx = {int(x): k for k, x in enumerate(t)}
    for k, x in enumerate(t):
        j = idx.get(int(x) - DAY)
        if j is not None:
            ret24[k] = px[k] / px[j] - 1
    s2 = np.where(pct_doi >= 0.8, np.sign(ret24), 0)
    s2 = np.nan_to_num(s2).astype(int)
    tt = last_before(mt, metrics["top_sum"], snap, 30 * 60_000)
    pct_tt = rolling_prev_stat(tt, kind="pct")
    s3 = np.where(pct_tt >= 0.9, -1, np.where(pct_tt <= 0.1, 1, 0)).astype(int)
    s3 = np.where(np.isnan(pct_tt), 0, s3)
    return {"S1": s1, "S2": s2, "S3": s3}


def trade_returns(t: np.ndarray, px: np.ndarray, funding: tuple[np.ndarray, np.ndarray], h_h: int) -> tuple[np.ndarray, np.ndarray]:
    """Por día t: g = retorno bruto a h horas - funding total en (t, t+h] (por unidad de posición larga). NaN si no hay precio a t+h."""
    idx = {int(x): k for k, x in enumerate(t)}
    ft, fr = funding
    cs = np.concatenate([[0.0], np.cumsum(fr)])
    g = np.full(len(t), np.nan)
    h = h_h * 3600_000
    for k, x in enumerate(t):
        j = idx.get(int(x) + h)
        if j is None:
            continue
        a = np.searchsorted(ft, x, side="right")
        b = np.searchsorted(ft, x + h, side="right")
        g[k] = (px[j] / px[k] - 1) - (cs[b] - cs[a])
    return g, np.full(len(t), 2 * FEE_SIDE)


def net_pnl(pos: np.ndarray, g: np.ndarray) -> np.ndarray:
    """Neto por día: pos*g - costo ida y vuelta si pos != 0 (NaN si g es NaN)."""
    return pos * g - 2 * FEE_SIDE * (pos != 0)


def circular_perm_p(pos: np.ndarray, g: np.ndarray, n_perm: int = 2000, min_shift: int = 30, seed: int = 7) -> float:
    """p unilateral: la serie de posiciones se desplaza circularmente; estadístico = media neta por operación."""
    ok = ~np.isnan(g)
    pos, g = pos[ok], g[ok]
    n = len(pos)
    if (pos != 0).sum() == 0 or n <= 2 * min_shift:
        return 1.0
    def stat(p):
        m = p != 0
        return float((p[m] * g[m] - 2 * FEE_SIDE).mean()) if m.any() else -np.inf
    obs = stat(pos)
    rng = np.random.default_rng(seed)
    shifts = rng.integers(min_shift, n - min_shift, n_perm)
    cnt = sum(stat(np.roll(pos, int(s))) >= obs for s in shifts)
    return (1 + cnt) / (1 + n_perm)


def block_bootstrap_ci(pos: np.ndarray, g: np.ndarray, block: int = 10, n_boot: int = 2000, seed: int = 11) -> tuple[float, float]:
    """IC 95 % de la media neta por operación (bootstrap de bloques de días consecutivos)."""
    ok = ~np.isnan(g)
    pos, g = pos[ok], g[ok]
    n = len(pos)
    if n < 2 * block or (pos != 0).sum() == 0:
        return (float("nan"), float("nan"))
    net = np.where(pos != 0, pos * g - 2 * FEE_SIDE, 0.0)
    act = (pos != 0).astype(float)
    rng = np.random.default_rng(seed)
    nb = -(-n // block)
    res = []
    for _ in range(n_boot):
        st = rng.integers(0, n - block + 1, nb)
        ix = (st[:, None] + np.arange(block)).ravel()[:n]
        a = act[ix].sum()
        if a > 0:
            res.append(net[ix].sum() / a)
    return (float(np.percentile(res, 2.5)), float(np.percentile(res, 97.5)))


def summarize(t: np.ndarray, pos: np.ndarray, g: np.ndarray, h_h: int) -> dict:
    ok = ~np.isnan(g)
    m = ok & (pos != 0)
    net = pos[m] * g[m] - 2 * FEE_SIDE
    daily = np.where(ok, np.where(pos != 0, (pos * g - 2 * FEE_SIDE) / (h_h / 24), 0.0), 0.0)[ok]
    sh = float(daily.mean() / daily.std() * np.sqrt(365)) if daily.std() > 0 else 0.0
    years = ((t[m] // DAY) // 365.2425 + 1970).astype(int)
    por_anio = {int(y): (int((years == y).sum()), float(net[years == y].mean())) for y in np.unique(years)}
    half = len(t[ok]) // 2
    tm = t[m]
    mid = t[ok][half] if ok.any() else 0
    return {"n": int(m.sum()), "exp_neta": float(net.mean()) if m.any() else float("nan"), "sharpe": sh,
            "ci": block_bootstrap_ci(pos, g), "p": circular_perm_p(pos, g), "por_anio": por_anio,
            "h1": float(net[tm < mid].mean()) if (tm < mid).any() else float("nan"),
            "h2": float(net[tm >= mid].mean()) if (tm >= mid).any() else float("nan")}


def passes(res: dict[str, dict]) -> bool:
    """Criterio pre-registrado: p < ALPHA y exp>0 en ambos activos, y exp>0 en la mayoría de años con n>=5 en ambos."""
    for r in res.values():
        yrs = [e for n, e in r["por_anio"].values() if n >= 5]
        if not (r["p"] < ALPHA and r["exp_neta"] > 0 and yrs and sum(e > 0 for e in yrs) > len(yrs) / 2):
            return False
    return True


def load_symbol(symbol: str, dir: Path = DIR):
    with np.load(dir / f"{symbol}_funding.npz") as z:
        funding = (z["t"], z["rate"])
    with np.load(dir / f"{symbol}_metrics.npz") as z:
        metrics = {k: z[k] for k in z.files}
    return funding, metrics


def run(symbols=("BTCUSDT", "ETHUSDT")) -> dict:
    out: dict = {}
    for s in symbols:
        funding, metrics = load_symbol(s)
        t, px = daily_opens(s)
        sig = build_signals(t, px, funding, metrics)
        for h in HORIZONS:
            g, _ = trade_returns(t, px, funding, h)
            for k, pos in sig.items():
                out.setdefault(f"{k}_{h}h", {})[s] = summarize(t, pos, g, h)
    return out


def main() -> int:
    res = run()
    for name, r in res.items():
        print(f"\n{name}  pasa={passes(r)}  (alpha={ALPHA:.4f})")
        for s, v in r.items():
            ya = " ".join(f"{y}:{n}/{e*100:+.2f}%" for y, (n, e) in v["por_anio"].items())
            print(f"  {s}: n={v['n']} exp={v['exp_neta']*100:+.3f}% IC95=[{v['ci'][0]*100:+.2f},{v['ci'][1]*100:+.2f}] "
                  f"Sharpe={v['sharpe']:+.2f} p={v['p']:.4f} mitad1={v['h1']*100:+.3f}% mitad2={v['h2']*100:+.3f}%\n     {ya}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
