"""Time-series momentum diario (Moskowitz-Ooi-Pedersen 2012). Pre-registro en docs/research/tendencia.md.

Sin look-ahead: la señal con cierre del día t (UTC) fija la posición que gana el retorno t -> t+1.
Costos: COST_SIDE por lado sobre |Δposición| + FUNDING_DAY por día sobre |posición| (siempre en contra).
"""
from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path

import numpy as np

HIST = Path(__file__).resolve().parents[2] / "data" / "hist" / "klines" / "1m"
COST_SIDE = 0.0005          # 0.05 % por lado
FUNDING_DAY = 0.0001 * 3    # 0.01 %/8 h
TARGET_VOL = 0.30           # anualizada
VOL_WIN = 20
CAP = 2.0
ALPHA = 0.05 / 6
# 6 configuraciones pre-registradas: (nombre, lookbacks, permite_short)
CONFIGS = [("L20_LS", (20,), True), ("L60_LS", (60,), True), ("C2060_LS", (20, 60), True),
           ("L20_LF", (20,), False), ("L60_LF", (60,), False), ("C2060_LF", (20, 60), False)]


def daily_closes(symbol: str, hist: Path = HIST) -> tuple[np.ndarray, np.ndarray]:
    """(días UTC en ms, cierre diario) desde los zips mensuales 1m; solo días completos."""
    days: dict[int, float] = {}
    cnt: dict[int, int] = {}
    for p in sorted(hist.glob(f"{symbol}-1m-*.zip")):
        with zipfile.ZipFile(p) as z, z.open(z.namelist()[0]) as fh:
            for line in io.TextIOWrapper(fh):
                if not line[:1].isdigit():
                    continue
                f = line.split(",", 5)
                d = int(f[0]) // 86_400_000
                days[d] = float(f[4])
                cnt[d] = cnt.get(d, 0) + 1
    ks = sorted(k for k in days if cnt[k] >= 1380)
    return np.array(ks, dtype=np.int64) * 86_400_000, np.array([days[k] for k in ks])


def resample(close_1m_ms: np.ndarray, close: np.ndarray, period_ms: int) -> tuple[np.ndarray, np.ndarray]:
    """Último cierre por bucket (p. ej. 4h = 14_400_000)."""
    b = close_1m_ms // period_ms
    last = np.r_[b[1:] != b[:-1], True]
    return b[last] * period_ms, close[last]


def positions(close: np.ndarray, lookbacks: tuple[int, ...], short: bool) -> np.ndarray:
    """Posición objetivo al cierre de t (usa solo close[:t+1]). NaN hasta tener datos."""
    n = len(close)
    ret = np.r_[np.nan, close[1:] / close[:-1] - 1]
    sig = np.full(n, np.nan)
    for t in range(max(lookbacks), n):
        sig[t] = np.mean([np.sign(close[t] / close[t - L] - 1) for L in lookbacks])
    if not short:
        sig = np.where(np.isnan(sig), np.nan, np.maximum(sig, 0.0))
    vol = np.full(n, np.nan)
    for t in range(VOL_WIN, n):
        vol[t] = np.std(ret[t - VOL_WIN + 1:t + 1], ddof=1) * np.sqrt(365)
    lev = np.minimum(CAP, TARGET_VOL / np.maximum(vol, 1e-9))
    return sig * lev


def pnl(close: np.ndarray, pos: np.ndarray, cost_side: float = COST_SIDE,
        funding: float = FUNDING_DAY) -> dict:
    """Retornos diarios netos. r[t+1] = pos[t]*ret[t+1] - costos. Devuelve arrays alineados a días 1..n-1."""
    p = np.nan_to_num(pos, nan=0.0)
    ret = close[1:] / close[:-1] - 1
    held = p[:-1]
    prev = np.r_[0.0, held[:-1]]
    turn = np.abs(held - prev)
    gross = held * ret
    net = gross - turn * cost_side - np.abs(held) * funding
    valid = ~np.isnan(pos[:-1])
    return {"net": net, "gross": gross, "turn": turn, "valid": valid, "ret": ret}


def sharpe(r: np.ndarray) -> float:
    s = np.std(r, ddof=1) if len(r) > 2 else 0.0
    return float(np.mean(r) / s * np.sqrt(365)) if s > 0 else 0.0


def max_dd(r: np.ndarray) -> float:
    eq = np.cumprod(1 + r)
    return float(np.min(eq / np.maximum.accumulate(eq) - 1)) if len(r) else 0.0


def metrics(r: np.ndarray, turn: np.ndarray, days_ms: np.ndarray) -> dict:
    ym = (days_ms // 86_400_000).astype("datetime64[D]")
    years = ym.astype("datetime64[Y]").astype(int) + 1970
    months = ym.astype("datetime64[M]").astype(int)
    pm = [float(np.prod(1 + r[months == m]) - 1) for m in np.unique(months)]
    return {"ret_anual": float(np.mean(r) * 365), "sharpe": sharpe(r), "max_dd": max_dd(r),
            "turnover_anual": float(np.sum(turn) / max(len(r), 1) * 365),
            "meses_pos": float(np.mean(np.array(pm) > 0)) if pm else 0.0,
            "por_anio": {int(y): {"ret": float(np.prod(1 + r[years == y]) - 1),
                                  "sharpe": sharpe(r[years == y])} for y in np.unique(years)}}


def block_null_p(pos: np.ndarray, ret: np.ndarray, observed: float, n: int = 2000, block: int = 20,
                 seed: int = 7) -> float:
    """p de Sharpe neto >= observado bajo señal aleatoria: se permutan bloques de la serie de posiciones
    (conserva exposición, rotación y vol-targeting; rompe la relación con el retorno futuro)."""
    rng = np.random.default_rng(seed)
    held = np.nan_to_num(pos[:-1], nan=0.0)
    valid = ~np.isnan(pos[:-1])
    held, ret = held[valid], ret[valid]
    nb = int(np.ceil(len(held) / block))
    blocks = [held[i * block:(i + 1) * block] for i in range(nb)]
    cnt = 0
    for _ in range(n):
        h = np.concatenate([blocks[i] for i in rng.permutation(nb)])[:len(ret)]
        prev = np.r_[0.0, h[:-1]]
        r = h * ret - np.abs(h - prev) * COST_SIDE - np.abs(h) * FUNDING_DAY
        cnt += sharpe(r) >= observed
    return float((cnt + 1) / (n + 1))


def run_symbol(symbol: str, n_boot: int = 2000, hist: Path = HIST) -> dict:
    d, c = daily_closes(symbol, hist)
    out: dict = {"dias": int(len(c)), "configs": {}}
    res = {}
    for name, lbs, sh in CONFIGS:
        pos = positions(c, lbs, sh)
        x = pnl(c, pos)
        v = x["valid"]
        m = metrics(x["net"][v], x["turn"][v], d[1:][v])
        m["sharpe_bruto"] = sharpe(x["gross"][v])
        m["p_azar"] = block_null_p(pos, x["ret"], sharpe(x["net"][v]), n_boot)
        out["configs"][name] = m
        res[name] = (pos, x)
    v0 = res[CONFIGS[0][0]][1]["valid"]
    ret = res[CONFIGS[0][0]][1]["ret"][v0]
    out["buy_hold"] = metrics(ret, np.zeros_like(ret), d[1:][v0])
    out["walk_forward"] = walk_forward(d, res)
    return out


def walk_forward(d: np.ndarray, res: dict) -> dict:
    """Para cada año Y con >=1 año previo: elige la config con mayor Sharpe neto en años < Y; evalúa en Y."""
    yrs = (d[1:] // 86_400_000).astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970
    first = next(iter(res.values()))[1]["valid"]
    oos, rows = [], {}
    for y in np.unique(yrs):
        tr = first & (yrs < y)
        if tr.sum() < 365:
            continue
        best = max(res, key=lambda k: sharpe(res[k][1]["net"][tr]))
        te = first & (yrs == y)
        oos.append(res[best][1]["net"][te])
        rows[int(y)] = {"elegida": best, "ret": float(np.prod(1 + oos[-1]) - 1), "sharpe": sharpe(oos[-1])}
    allr = np.concatenate(oos) if oos else np.array([])
    return {"anios": rows, "sharpe_oos": sharpe(allr), "max_dd_oos": max_dd(allr),
            "anios_pos": int(sum(r["ret"] > 0 for r in rows.values())), "n_anios": len(rows)}


if __name__ == "__main__":
    syms = sys.argv[1:] or ["BTCUSDT", "ETHUSDT"]
    print(json.dumps({s: run_symbol(s) for s in syms}, indent=1, default=float))
