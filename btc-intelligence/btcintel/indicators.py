"""Indicadores técnicos clásicos, todos CAUSALES (el valor en i solo usa datos <= i).

Se usan como complemento/confirmación; el motor no depende exclusivamente de ellos.
"""
from __future__ import annotations

import numpy as np

DAY_MS = 86_400_000


def ema(x: np.ndarray, n: int) -> np.ndarray:
    out = np.empty_like(x, dtype=np.float64)
    if len(x) == 0:
        return out
    a = 2.0 / (n + 1.0)
    acc = x[0]
    for i, v in enumerate(x):
        acc = a * v + (1 - a) * acc if i else v
        out[i] = acc
    return out


def wilder(x: np.ndarray, n: int) -> np.ndarray:
    """Media de Wilder (RMA): arranca con media simple de los primeros n valores."""
    out = np.full(len(x), np.nan)
    if len(x) < n:
        return out
    acc = float(np.mean(x[:n]))
    out[n - 1] = acc
    for i in range(n, len(x)):
        acc = (acc * (n - 1) + x[i]) / n
        out[i] = acc
    return out


def true_range(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    pc = np.concatenate(([c[0]], c[:-1])) if len(c) else c
    return np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))


def atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int = 14) -> np.ndarray:
    return wilder(true_range(h, l, c), n)


def rsi(c: np.ndarray, n: int = 14) -> np.ndarray:
    d = np.diff(c, prepend=c[0]) if len(c) else c
    up = wilder(np.maximum(d, 0.0), n)
    dn = wilder(np.maximum(-d, 0.0), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = up / dn
        out = 100.0 - 100.0 / (1.0 + rs)
    out[(dn == 0) & (up > 0)] = 100.0
    out[(dn == 0) & (up == 0)] = 50.0
    return out


def macd(c: np.ndarray, fast: int = 12, slow: int = 26, sig: int = 9) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    line = ema(c, fast) - ema(c, slow)
    signal = ema(line, sig)
    return line, signal, line - signal


def vwap(t: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, v: np.ndarray) -> np.ndarray:
    """VWAP con reinicio diario a las 00:00 UTC."""
    tp = (h + l + c) / 3.0
    day = (t // DAY_MS).astype(np.int64)
    out = np.empty(len(c))
    pv = vv = 0.0
    prev = None
    for i in range(len(c)):
        if day[i] != prev:
            pv = vv = 0.0
            prev = day[i]
        pv += tp[i] * v[i]
        vv += v[i]
        out[i] = pv / vv if vv > 0 else tp[i]
    return out


def supertrend(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int = 10, mult: float = 3.0) -> tuple[np.ndarray, np.ndarray]:
    """Devuelve (línea, dirección +1/−1). Formulación estándar con bandas finales."""
    a = atr(h, l, c, n)
    mid = (h + l) / 2.0
    up_b = mid + mult * a
    lo_b = mid - mult * a
    line = np.full(len(c), np.nan)
    dirn = np.zeros(len(c))
    fu = fl = np.nan
    d = 1
    for i in range(len(c)):
        if np.isnan(a[i]):
            continue
        nu, nl = up_b[i], lo_b[i]
        if not np.isnan(fu):
            nu = nu if (nu < fu or c[i - 1] > fu) else fu
            nl = nl if (nl > fl or c[i - 1] < fl) else fl
            if d == 1 and c[i] < nl:
                d = -1
            elif d == -1 and c[i] > nu:
                d = 1
        fu, fl = nu, nl
        dirn[i] = d
        line[i] = fl if d == 1 else fu
    return line, dirn


def bb_width(c: np.ndarray, n: int = 20, k: float = 2.0) -> np.ndarray:
    """Ancho relativo de Bollinger (2k·σ/media) con ventana causal."""
    out = np.full(len(c), np.nan)
    if len(c) < n:
        return out
    w = np.lib.stride_tricks.sliding_window_view(c, n)
    m = w.mean(axis=1)
    s = w.std(axis=1)
    out[n - 1:] = 2 * k * s / m
    return out


def pct_rank(x: np.ndarray, i: int, lookback: int) -> float:
    """Percentil (0–1) de x[i] dentro de x[i-lookback+1 .. i], ignorando NaN. Causal."""
    w = x[max(0, i - lookback + 1): i + 1]
    w = w[~np.isnan(w)]
    if len(w) < 10 or np.isnan(x[i]):
        return float("nan")
    return float(np.mean(w <= x[i]))
