"""Features causales al cierre de cada vela (15m/1h) y etiquetas de triple barrera con costos.

La fila k usa solo velas con índice <= k (cierre en t_k = apertura_k + tf). Las etiquetas usan el arnés de research
(entrada en la apertura del primer 1m >= t_k, stop/tp en múltiplos de ATR, horizonte fijo, costo por lado)."""
from __future__ import annotations

import numpy as np

from .. import indicators as ind
from ..bars import Bar, bars_to_arrays, resample
from ..research.harness import COST, SP_MAX, SP_MIN, Market, sim

H_MS = 3_600_000
NAMES = ["r1", "r4", "r12", "r24", "r72", "atr_pct", "vol_ratio", "pos24", "pos120", "d_ema20", "d_ema50", "d_ema200",
         "tsmom", "delta1", "delta12", "cvd_slope", "vol_rel", "h_sin", "h_cos", "d_sin", "d_cos",
         "bias", "estructura", "tendencia", "flujo"]


def _lag(x: np.ndarray, k: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    out[k:] = x[:-k] if k else x
    return out


def _roll(x: np.ndarray, n: int, fn) -> np.ndarray:
    """Ventana [k-n+1, k] (incluye la vela actual). NaN en las primeras n-1."""
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        w = np.lib.stride_tricks.sliding_window_view(x, n)
        out[n - 1:] = fn(w)
    return out


def build_features(a: dict, tf_ms: int = H_MS, bias: dict | None = None) -> dict[str, np.ndarray]:
    """a: arreglos t,o,h,l,c,v,bv de velas de tf_ms. bias: salida de bias.score_series (solo tf=1h). Devuelve {nombre: arreglo}."""
    t, h, l, c, v, bv = (np.asarray(a[k], float) for k in ("t", "h", "l", "c", "v", "bv"))
    lc = np.log(c)
    f: dict[str, np.ndarray] = {}
    atr = ind.atr(h, l, c, 14)
    for nm, k in (("r1", 1), ("r4", 4), ("r12", 12), ("r24", 24), ("r72", 72)):
        f[nm] = lc - _lag(lc, k)
    f["atr_pct"] = atr / c
    lr = np.diff(lc, prepend=lc[0])
    s24, s120 = _roll(lr, 24, lambda w: w.std(axis=1)), _roll(lr, 120, lambda w: w.std(axis=1))
    f["vol_ratio"] = s24 / s120
    for nm, n in (("pos24", 24), ("pos120", 120)):
        hi, lo = _roll(h, n, lambda w: w.max(axis=1)), _roll(l, n, lambda w: w.min(axis=1))
        f[nm] = (c - lo) / np.where(hi > lo, hi - lo, np.nan)
    for nm, n in (("d_ema20", 20), ("d_ema50", 50), ("d_ema200", 200)):
        e = ind.ema(c, n)
        e[: n - 1] = np.nan
        f[nm] = (c - e) / atr
    f["tsmom"] = sum(np.sign(lc - _lag(lc, k)) for k in (24, 72, 168)) / 3
    d = 2 * bv - v
    f["delta1"] = d / np.where(v > 0, v, np.nan)
    sv = _roll(v, 12, lambda w: w.sum(axis=1))
    f["delta12"] = _roll(d, 12, lambda w: w.sum(axis=1)) / np.where(sv > 0, sv, np.nan)
    cvd = np.cumsum(d)
    sv24 = _roll(v, 24, lambda w: w.sum(axis=1))
    f["cvd_slope"] = (cvd - _lag(cvd, 24)) / np.where(sv24 > 0, sv24, np.nan)
    mv = _roll(v, 72, lambda w: w.mean(axis=1))
    f["vol_rel"] = v / np.where(mv > 0, mv, np.nan)
    hr = (t // 3_600_000) % 24 + ((t % 3_600_000) / 3_600_000)
    dw = (t // 86_400_000 + 4) % 7
    f["h_sin"], f["h_cos"] = np.sin(2 * np.pi * hr / 24), np.cos(2 * np.pi * hr / 24)
    f["d_sin"], f["d_cos"] = np.sin(2 * np.pi * dw / 7), np.cos(2 * np.pi * dw / 7)
    nan = np.full(len(c), np.nan)
    for nm, key in (("bias", "score"), ("estructura", "estructura"), ("tendencia", "tendencia"), ("flujo", "flujo")):
        f[nm] = np.asarray(bias[key], float) if bias is not None and key in bias else nan
    return f


def matrix(f: dict[str, np.ndarray], names: list[str] | None = None) -> np.ndarray:
    names = names or NAMES
    return np.column_stack([f[n] for n in names])


def label_side(m: Market, t_close: np.ndarray, atr_pct: np.ndarray, d: int, k_stop: float = 1.5, rr: float = 2.0,
               horizon_h: int = 48, cost: float = COST) -> dict[str, np.ndarray]:
    """Triple barrera por muestra: stop = k_stop*ATR (acotado a [SP_MIN, SP_MAX]), tp = rr*stop. Devuelve net_r, y (net_r>0),
    t_exit (para purga) y NaN si no hay ATR o datos."""
    n = len(t_close)
    net_r, t_exit = np.full(n, np.nan), np.full(n, np.nan)
    for i in range(n):
        ap = atr_pct[i]
        if not np.isfinite(ap):
            continue
        sp = min(max(k_stop * ap, SP_MIN), SP_MAX)
        r = sim(m, int(t_close[i]), d, sp, rr * sp, horizon_h, cost)
        if r:
            net_r[i], t_exit[i] = r["net_r"], r["t_exit"]
    return {"net_r": net_r, "y": np.where(np.isnan(net_r), np.nan, (net_r > 0).astype(float)), "t_exit": t_exit}


def load_bars_tf(bars1m: list[Bar], tf_ms: int) -> dict:
    return bars_to_arrays(resample(bars1m, tf_ms))
