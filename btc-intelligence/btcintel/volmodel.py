"""Modelo de volatilidad esperada HAR-RV (Corsi 2009) con bandas conformales y validación walk-forward.

Solo se declara utilizable (`usar=true`) si, fuera de muestra y con datos reales, supera a EWMA (RiskMetrics λ=0.94)
en QLIKE con significancia (Diebold-Mariano HAC, una cola) y la cobertura empírica de las bandas 80/95 % queda
a ±3 pp del nominal. Todo es causal: el rasgo en el bloque t usa solo bloques <= t.

Unidades: bloques de 5 min. rv = suma de retornos log^2 de 1m del bloque. Horizontes: 5m=1, 15m=3, 1h=12 bloques.
Objetivo: log de la RV media por bloque en t+1..t+h (OLS) + corrección de sesgo (smearing de Duan).
Bandas: cuantiles conformales (split, calibración posterior al ajuste) de |movimiento| / sigma_h.
Solo numpy.
"""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np

from .config import ROOT

BLOCK = 5                       # velas de 1m por bloque
MINUTE_MS = 60_000
BLOCK_MS = BLOCK * MINUTE_MS
HORIZONS = {"5m": 1, "15m": 3, "1h": 12}
WINDOWS = (3, 12, 288)          # corto 15m, medio 1h, largo 1 día (en bloques)
LAMBDA = 0.94
ATR_N = 14
RANGE_K = 1.596                 # E[rango]/sigma de un movimiento browniano (conversión ATR -> sigma)
EPS = 1e-14
Q80, Q95 = (0.10, 0.90), (0.025, 0.975)
TOL_COV = 0.03
ALPHA = 0.05


# ---------------------------------------------------------------- datos
def block_arrays(bars: dict) -> dict:
    """Agrupa velas de 1m contiguas en bloques de 5m completos."""
    c = np.asarray(bars["c"], float)
    h = np.asarray(bars.get("h", c), float)
    lo = np.asarray(bars.get("l", c), float)
    if c.ndim != 1 or h.shape != c.shape or lo.shape != c.shape:
        raise ValueError("Los precios deben ser series unidimensionales de la misma longitud.")
    if any(not np.all(np.isfinite(prices) & (prices > 0)) for prices in (c, h, lo)):
        raise ValueError("Se requieren precios finitos y positivos.")
    n = len(c)
    r = np.zeros(n)
    r[1:] = np.diff(np.log(c))
    if "t" in bars:
        timestamps = np.asarray(bars["t"])
        if (timestamps.shape != c.shape or timestamps.dtype.kind not in "iuf"
                or not np.all(timestamps % MINUTE_MS == 0)
                or not np.all(np.diff(timestamps) == MINUTE_MS)):
            raise ValueError("Se requieren velas de 1m alineadas, ordenadas y contiguas, sin duplicados.")
        bid = timestamps // BLOCK_MS
        _, start, cnt = np.unique(bid, return_index=True, return_counts=True)
        ok = cnt == BLOCK
        idx = start[ok][:, None] + np.arange(BLOCK)[None, :]
    else:
        m = n // BLOCK
        idx = (n - m * BLOCK) + np.arange(m * BLOCK).reshape(m, BLOCK)
    return {"rv": (r[idx] ** 2).sum(1), "h": h[idx].max(1), "l": lo[idx].min(1), "c": c[idx[:, -1]]}


def synthetic_bars(n_min: int, seed: int = 0) -> dict:
    """Precio sintético con log-vol AR(1) por bloque (SOLO pruebas; nunca es evidencia real)."""
    rng = np.random.default_rng(seed)
    nb = n_min // BLOCK
    lv = np.zeros(nb)
    e = rng.normal(0, 0.15, nb)
    for i in range(1, nb):
        lv[i] = 0.97 * lv[i - 1] + e[i]
    sig = 0.0003 * np.exp(lv)                       # sigma por vela de 1m
    r = np.repeat(sig, BLOCK) * rng.standard_normal(nb * BLOCK)
    c = 60_000 * np.exp(np.cumsum(r))
    sp = np.abs(rng.normal(0, 1, nb * BLOCK)) * np.repeat(sig, BLOCK) * 0.7
    return {"t": np.arange(nb * BLOCK, dtype=np.int64) * 60_000, "c": c, "h": c * (1 + sp), "l": c * (1 - sp)}


# ---------------------------------------------------------------- HAR
def rolling_mean(x: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) >= w:
        cs = np.concatenate([[0.0], np.cumsum(x)])
        out[w - 1:] = (cs[w:] - cs[:-w]) / w
    return out


def har_features(rv: np.ndarray, windows=WINDOWS) -> np.ndarray:
    """Matriz [1, log m_w1, log m_w2, log m_w3]; fila t usa solo bloques <= t (NaN al inicio)."""
    cols = [np.ones(len(rv))] + [np.log(np.maximum(rolling_mean(rv, w), EPS)) for w in windows]
    return np.column_stack(cols)


def fut_mean(rv: np.ndarray, h: int) -> np.ndarray:
    """RV media por bloque en t+1..t+h (NaN si falta futuro)."""
    out = np.full(len(rv), np.nan)
    if len(rv) > h:
        cs = np.concatenate([[0.0], np.cumsum(rv)])
        out[: len(rv) - h] = (cs[h + 1:] - cs[1:len(rv) - h + 1]) / h
    return out


def fut_move(c: np.ndarray, h: int) -> np.ndarray:
    out = np.full(len(c), np.nan)
    if len(c) > h:
        out[: len(c) - h] = np.abs(np.log(c[h:] / c[:-h]))
    return out


def fit_har(X: np.ndarray, y: np.ndarray) -> dict:
    """OLS de log(y) sobre X; devuelve coef y smearing de Duan."""
    ly = np.log(np.maximum(y, EPS))
    beta, *_ = np.linalg.lstsq(X, ly, rcond=None)
    res = ly - X @ beta
    return {"coef": beta.tolist(), "smear": float(np.mean(np.exp(res)))}


def har_pred(X: np.ndarray, fit: dict) -> np.ndarray:
    return np.exp(X @ np.asarray(fit["coef"])) * fit["smear"]


# ---------------------------------------------------------------- baselines
def ewma_var(rv: np.ndarray, lam: float = LAMBDA) -> np.ndarray:
    s = np.empty(len(rv))
    s[0] = rv[0]
    for i in range(1, len(rv)):
        s[i] = lam * s[i - 1] + (1 - lam) * rv[i]
    s[:50] = np.nan                                  # calentamiento
    return s


def atr_var(blk: dict, n: int = ATR_N) -> np.ndarray:
    c, h, lo = blk["c"], blk["h"], blk["l"]
    pc = np.concatenate([[c[0]], c[:-1]])
    tr = (np.maximum(h, pc) - np.minimum(lo, pc)) / pc
    return (rolling_mean(tr, n) / RANGE_K) ** 2


def last_var(rv: np.ndarray, h: int) -> np.ndarray:
    return rolling_mean(rv, h)


# ---------------------------------------------------------------- métricas
def qlike(y, f):
    f = np.maximum(f, EPS)
    y = np.maximum(y, EPS)
    return y / f - np.log(y / f) - 1.0


def dm_test(d: np.ndarray, lag: int) -> tuple[float, float]:
    """Diebold-Mariano con varianza HAC (Bartlett). d = pérdida_modelo - pérdida_base. p una cola (H1: modelo mejor)."""
    d = d[np.isfinite(d)]
    T = len(d)
    if T < 30:
        return float("nan"), 1.0
    dm = d - d.mean()
    v = float(dm @ dm) / T
    for k in range(1, min(lag, T - 1) + 1):
        v += 2 * (1 - k / (lag + 1)) * float(dm[k:] @ dm[:-k]) / T
    if v <= 0:
        return float("nan"), 1.0
    stat = d.mean() / math.sqrt(v / T)
    return float(stat), 0.5 * (1 + math.erf(stat / math.sqrt(2)))


def _conformal(ratio: np.ndarray) -> dict:
    def q(p):
        return float(np.quantile(ratio, p))

    return {"mean": float(ratio.mean()), "q80": [q(Q80[0]), q(Q80[1])], "q95": [q(Q95[0]), q(Q95[1])]}


def _fold(X, y, mv, h, tr_idx, cal_idx) -> dict:
    fit = fit_har(X[tr_idx], y[tr_idx])
    F = har_pred(X[cal_idx], fit)
    ratio = mv[cal_idx] / np.sqrt(F * h)
    fit["conf"] = _conformal(ratio)
    return fit


def _band(fit: dict, F: np.ndarray, h: int):
    sig = np.sqrt(F * h)
    c = fit["conf"]
    return sig, sig * c["q80"][0], sig * c["q80"][1], sig * c["q95"][0], sig * c["q95"][1]


# ---------------------------------------------------------------- entrenamiento/validación
def fit_horizon(blk: dict, h: int, windows=WINDOWS, cal_frac: float = 0.25) -> dict | None:
    """Ajuste final (train + calibración conformal posterior) con todos los datos disponibles."""
    X, y, mv = har_features(blk["rv"], windows), fut_mean(blk["rv"], h), fut_move(blk["c"], h)
    ok = np.where(np.isfinite(X).all(1) & np.isfinite(y) & np.isfinite(mv))[0]
    if len(ok) < 200:
        return None
    nc = int(len(ok) * cal_frac)
    tr, cal = ok[: len(ok) - nc - h], ok[len(ok) - nc:]
    fit = _fold(X, y, mv, h, tr, cal)
    fit["windows"] = list(windows)
    return fit


def walk_forward(blk: dict, h: int, windows=WINDOWS, start_frac=0.5, step=576, cal_frac=0.25) -> dict | None:
    rv = blk["rv"]
    if len(rv) < 400:
        return None
    X, y, mv = har_features(rv, windows), fut_mean(rv, h), fut_move(blk["c"], h)
    base = {"ewma": ewma_var(rv)[:], "atr": atr_var(blk), "ult": last_var(rv, h)}
    ok = np.where(np.isfinite(X).all(1) & np.isfinite(y) & np.isfinite(mv) & np.isfinite(base["ewma"])
                  & np.isfinite(base["atr"]) & np.isfinite(base["ult"]))[0]
    n = len(ok)
    if n < 400:
        return None
    pred, idx = [], []
    cov = {"b80": [], "b95": []}
    s = int(n * start_frac)
    while s < n:
        e = min(s + step, n)
        pre = ok[:s]                        # el objetivo de pre[-1] (t+h) puede rebasar s: se recorta con h
        pre = pre[pre + h <= ok[s]] if s < n else pre
        nc = int(len(pre) * cal_frac)
        tr, cal = pre[: len(pre) - nc - h], pre[len(pre) - nc:]
        if len(tr) < 100 or len(cal) < 50:
            s = e
            continue
        fit = _fold(X, y, mv, h, tr, cal)
        te = ok[s:e]
        F = har_pred(X[te], fit)
        _, l80, u80, l95, u95 = _band(fit, F, h)
        cov["b80"] += list((mv[te] >= l80) & (mv[te] <= u80))
        cov["b95"] += list((mv[te] >= l95) & (mv[te] <= u95))
        pred += list(F)
        idx += list(te)
        s = e
    if len(idx) < 200:
        return None
    idx = np.array(idx)
    pred = np.array(pred)
    yt = y[idx]
    out = {"n_oos": int(len(idx))}
    losses = {"har": qlike(yt, pred)}
    mse = {"har": float(np.mean((yt - pred) ** 2))}
    for k, v in base.items():
        fv = v[idx]
        losses[k] = qlike(yt, fv)
        mse[k] = float(np.mean((yt - fv) ** 2))
    out["qlike"] = {k: float(np.mean(v)) for k, v in losses.items()}
    out["mse"] = mse
    lag = max(2 * h, 12)
    stat, p = dm_test(losses["har"] - losses["ewma"], lag)
    out["dm_vs_ewma"] = {"stat": stat, "p_una_cola": p}
    out["cobertura"] = {"b80": float(np.mean(cov["b80"])), "b95": float(np.mean(cov["b95"]))}
    return out


def evaluate(bars: dict, datos_reales: bool, windows=WINDOWS, step=576, start_frac=0.5) -> dict:
    blk = block_arrays(bars)
    res = {"usar": False, "motivo": "", "datos_reales": bool(datos_reales), "generado": int(time.time()),
           "bloque_ms": BLOCK_MS, "n_bloques": int(len(blk["rv"])), "horizontes": {}}
    razones = []
    for name, h in HORIZONS.items():
        wf = walk_forward(blk, h, windows, start_frac, step)
        fit = fit_horizon(blk, h, windows)
        if wf is None or fit is None:
            res["horizontes"][name] = {"usar": False, "motivo": "datos insuficientes", "h_bloques": h}
            razones.append(f"{name}: datos insuficientes")
            continue
        why = []
        if wf["dm_vs_ewma"]["p_una_cola"] >= ALPHA or wf["qlike"]["har"] >= wf["qlike"]["ewma"]:
            why.append("no supera a EWMA (QLIKE, DM)")
        for key, nom in (("b80", 0.80), ("b95", 0.95)):
            if abs(wf["cobertura"][key] - nom) > TOL_COV:
                why.append(f"cobertura {key} {wf['cobertura'][key]:.3f} fuera de ±3pp")
        if not datos_reales:
            why.append("datos no reales")
        res["horizontes"][name] = {"usar": not why, "motivo": "; ".join(why) or "validado", "h_bloques": h,
                                   "modelo": fit, "oos": wf}
        razones += [f"{name}: {w}" for w in why]
    res["usar"] = bool(res["horizontes"]) and all(v["usar"] for v in res["horizontes"].values())
    res["motivo"] = "validado fuera de muestra" if res["usar"] else " | ".join(razones)
    return res


# ---------------------------------------------------------------- uso
def _hname(horizon) -> str:
    if isinstance(horizon, (int, float)):
        horizon = {5: "5m", 15: "15m", 60: "1h"}[int(horizon)]
    if horizon not in HORIZONS:
        raise ValueError(f"horizonte no soportado: {horizon}")
    return horizon


def forecast(bars_1m: dict, model: dict, horizon, force: bool = False) -> dict | None:
    """Pronóstico del |movimiento| esperado (%) y bandas. None si el modelo no está validado (salvo force=True)."""
    name = _hname(horizon)
    hm = model.get("horizontes", {}).get(name)
    if not hm or "modelo" not in hm or (not force and not (model.get("usar") and hm.get("usar"))):
        return None
    fit, h = hm["modelo"], hm["h_bloques"]
    try:
        blk = block_arrays(bars_1m)
    except ValueError:
        return None
    if not len(blk["rv"]):
        return None
    X = har_features(blk["rv"], tuple(fit["windows"]))[-1:]
    if not np.isfinite(X).all():
        return None
    F = har_pred(X, fit)
    sig, l80, u80, l95, u95 = (float(v[0]) * 100 for v in _band(fit, F, h))
    return {"move_pct": float(sig * fit["conf"]["mean"]), "band80": (l80, u80), "band95": (l95, u95),
            "sigma_pct": sig, "horizonte": name}


def stop_from_vol(fc: dict, price: float | None = None, side: str | None = None, k: float = 1.5) -> dict:
    """Distancia de stop = k × movimiento esperado (solo cálculo). side: 'long'|'short'."""
    d = k * fc["move_pct"]
    out = {"dist_pct": d, "k": k}
    if price:
        out["dist_abs"] = price * d / 100
        if side in ("long", "short"):
            out["stop"] = price - out["dist_abs"] if side == "long" else price + out["dist_abs"]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="btcintel.volmodel")
    ap.add_argument("--months", nargs="*", default=[], help="p.ej. 2026-09 2026-10")
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--synthetic", action="store_true", help="datos sintéticos (usar quedará en false)")
    ap.add_argument("--out", default=str(ROOT / "data" / "volmodel.json"))
    a = ap.parse_args(argv)
    if a.synthetic:
        bars, real = synthetic_bars(60 * 24 * 60), False
    else:
        if not a.months:
            ap.error("indica --months o --synthetic")
        from .backtest.data import load_klines
        kl = load_klines(a.symbol, "1m", a.months)
        bars = {k: np.array([getattr(b, k) for b in kl], float) for k in ("c", "h", "l")}
        bars["t"] = np.array([b.t for b in kl], np.int64)
        real = True
    try:
        res = evaluate(bars, real)
    except ValueError as exc:
        ap.error(str(exc))
    p = Path(a.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(res, indent=1))
    print(f"usar={res['usar']} | {res['motivo']}")
    for k, v in res["horizontes"].items():
        o = v.get("oos")
        if o:
            print(f"{k}: QLIKE har={o['qlike']['har']:.4f} ewma={o['qlike']['ewma']:.4f} atr={o['qlike']['atr']:.4f} "
                  f"ult={o['qlike']['ult']:.4f} DM p={o['dm_vs_ewma']['p_una_cola']:.3f} cob={o['cobertura']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
