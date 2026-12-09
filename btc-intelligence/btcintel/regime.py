"""Clasificador CAUSAL de régimen de mercado con velas: (tendencia | lateral) × (volatilidad alta | baja).

Motivación: los detectores de `features.bar_evidence` usan el mismo peso en todo mercado, pero los de seguimiento
(tendencia, ruptura) suelen servir en tendencia y fallar en lateral, y los contrarios (absorción, trampa, RSI extremo)
al revés. Este módulo SOLO clasifica; los multiplicadores por (detector, régimen) los estima y valida fuera de muestra
`btcintel/backtest/regime_bt.py` y se aplican con `adjust()` únicamente si el archivo dice `usar: true`.

Medidas (todas usan solo velas <= i):
- Tendencia: eficiencia de Kaufman ER_n = |log c[i] − log c[i−n]| / Σ|Δlog c| en n velas, normalizada contra el paseo
  aleatorio: z = ER·√n·√(2/π) ≈ |N(0,1)| si no hay tendencia (E|S| = σ√n·√(2/π), Σ|Δ| ≈ nσ√(2/π)). `trend` = signo·z.
- Volatilidad: desviación estándar de log-retornos en `vol_n` velas; `vol_pct` = percentil frente a las `pct_w` velas
  ANTERIORES (no incluye la actual).
- Ratio de varianza VR(q) (Lo–MacKinlay, ventana `vr_w`): solo informativo (>1 persistencia, <1 reversión).

Umbrales: el de tendencia es el percentil móvil (q_in / q_out) de |z| en las `pct_w` velas anteriores, recalculado
cada `step` velas y ACOTADO a [t_in_min, t_in_max] / [t_out_min, t_out_max] (anclas del paseo aleatorio: si todo el
periodo es tendencial, un percentil puro clasificaría la mitad como lateral). El de volatilidad es percentil puro.
Histéresis: entra en tendencia si |z| ≥ T_in y sale si |z| < T_out (T_out < T_in); vol alta si vol_pct ≥ v_in, baja si
≤ v_out; además cada dimensión permanece al menos `min_dwell` velas tras un cambio.

Nota de uso en vivo: la histéresis depende del inicio del arreglo; con buffers de >= 1500 velas el estado converge.
"""
from __future__ import annotations

import dataclasses
import json
import math
from pathlib import Path

import numpy as np

REGIMES = ("lateral_vol_baja", "lateral_vol_alta", "tendencia_vol_baja", "tendencia_vol_alta")  # código = 2·tend + volalta
UNDEFINED = "indefinido"

DEFAULTS = {
    "er_n": 40, "vol_n": 30, "vr_q": 5, "vr_w": 120,
    "pct_w": 1000, "min_hist": 200, "step": 10,
    "q_in": 80.0, "q_out": 55.0,
    "t_in_min": 1.6, "t_in_max": 2.2, "t_out_min": 0.9, "t_out_max": 1.2,
    "v_in": 0.65, "v_out": 0.35, "min_dwell": 10,
}
_K = math.sqrt(2 / math.pi)


def _params(p: dict | None) -> dict:
    q = dict(DEFAULTS)
    if p:
        q.update({k: v for k, v in p.items() if k in DEFAULTS})
    return q


def _rolling_sum(x: np.ndarray, n: int) -> np.ndarray:
    """Suma de x[i−n+1..i] (NaN si i < n−1)."""
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        cs = np.concatenate(([0.0], np.cumsum(x)))
        out[n - 1:] = cs[n:] - cs[:-n]
    return out


def _past_pct_rank(x: np.ndarray, w: int, min_hist: int, chunk: int = 4096) -> np.ndarray:
    """Fracción de x[i−w..i−1] (sin NaN) estrictamente menor que x[i] (+ media de empates). Causal."""
    n = len(x)
    out = np.full(n, np.nan)
    if n <= min_hist:
        return out
    xp = np.concatenate((np.full(w, np.nan), x))       # xp[i+w] = x[i]; ventana previa = xp[i .. i+w−1]
    for s in range(min_hist, n, chunk):
        e = min(n, s + chunk)
        win = np.lib.stride_tricks.sliding_window_view(xp[s:e + w - 1], w)[: e - s]
        cur = x[s:e, None]
        valid = ~np.isnan(win)
        cnt = valid.sum(1)
        lt = np.sum(valid & (win < cur), 1)
        eq = np.sum(valid & (win == cur), 1)
        r = (lt + 0.5 * eq) / np.maximum(cnt, 1)
        r[(cnt < min_hist) | np.isnan(x[s:e])] = np.nan
        out[s:e] = r
    return out


def measures(a: dict[str, np.ndarray], params: dict | None = None) -> dict[str, np.ndarray]:
    """Series causales: trend (z firmado), er, vol, vol_pct, vr."""
    p = _params(params)
    c = np.asarray(a["c"], dtype=float)
    N = len(c)
    lc = np.log(c) if N else c
    lr = np.diff(lc, prepend=lc[0]) if N else c
    n = p["er_n"]
    path = _rolling_sum(np.abs(lr), n)
    move = np.full(N, np.nan)
    if N > n:
        move[n:] = lc[n:] - lc[:-n]
    path_ok = np.where(path > 0, path, np.nan)
    er = np.abs(move) / path_ok
    trend = np.sign(move) * er * math.sqrt(n) * _K
    # volatilidad realizada (excluye lr[0] = 0 vía ventana que empieza en i−vol_n+1 >= 1)
    vn = p["vol_n"]
    s1, s2 = _rolling_sum(lr, vn), _rolling_sum(lr * lr, vn)
    vol = np.sqrt(np.maximum(s2 / vn - (s1 / vn) ** 2, 0.0))
    if N:
        vol[:vn] = np.nan
    vol_pct = _past_pct_rank(vol, p["pct_w"], p["min_hist"])
    # ratio de varianza con sumas solapadas de q retornos
    q, w = p["vr_q"], p["vr_w"]
    rq = np.full(N, np.nan)
    if N > q:
        rq[q:] = lc[q:] - lc[:-q]
    v1 = _rolling_sum(lr * lr, w) / w - (_rolling_sum(lr, w) / w) ** 2
    rq0 = np.nan_to_num(rq)
    vq = _rolling_sum(rq0 * rq0, w) / w - (_rolling_sum(rq0, w) / w) ** 2
    vr = vq / np.where(v1 > 0, q * v1, np.nan)
    if N:
        vr[: q + w] = np.nan
    return {"trend": trend, "er": er, "vol": vol, "vol_pct": vol_pct, "vr": vr}


def _trend_thresholds(absz: np.ndarray, p: dict) -> tuple[np.ndarray, np.ndarray]:
    """Umbrales de entrada/salida por percentil móvil de |z| en velas ANTERIORES, recalculados cada `step`."""
    N = len(absz)
    t_in = np.full(N, float(np.clip(1.65, p["t_in_min"], p["t_in_max"])))
    t_out = np.full(N, float(np.clip(1.0, p["t_out_min"], p["t_out_max"])))
    w, step, mh = p["pct_w"], max(1, p["step"]), p["min_hist"]
    cur_in, cur_out = t_in[0], t_out[0]
    for i in range(N):
        if i % step == 0:
            hist = absz[max(0, i - w):i]
            hist = hist[~np.isnan(hist)]
            if len(hist) >= mh:
                qi, qo = np.percentile(hist, [p["q_in"], p["q_out"]])
                cur_in = float(np.clip(qi, p["t_in_min"], p["t_in_max"]))
                cur_out = float(min(np.clip(qo, p["t_out_min"], p["t_out_max"]), cur_in - 0.1))
        t_in[i], t_out[i] = cur_in, cur_out
    return t_in, t_out


def classify_series(a: dict[str, np.ndarray], params: dict | None = None) -> dict[str, np.ndarray]:
    """Régimen por vela (código 0..3 según REGIMES, −1 = indefinido) con histéresis. Causal: el valor en i solo usa <= i."""
    p = _params(params)
    ms = measures(a, p)
    z, vp = ms["trend"], ms["vol_pct"]
    absz = np.abs(z)
    t_in, t_out = _trend_thresholds(absz, p)
    N = len(z)
    code = np.full(N, -1, dtype=int)
    is_tr, hi_v = False, False
    started = False
    since_t = since_v = 10**9
    dwell = p["min_dwell"]
    for i in range(N):
        zi, vi = absz[i], vp[i]
        if zi != zi or vi != vi:
            continue
        if not started:                       # estado inicial sin histéresis
            is_tr, hi_v, started = zi >= t_in[i], vi >= 0.5, True
            since_t = since_v = 0
        else:
            since_t += 1
            since_v += 1
            if since_t >= dwell:
                nt = (zi >= t_out[i]) if is_tr else (zi >= t_in[i])
                if nt != is_tr:
                    is_tr, since_t = nt, 0
            if since_v >= dwell:
                nv = (vi > p["v_out"]) if hi_v else (vi >= p["v_in"])
                if nv != hi_v:
                    hi_v, since_v = nv, 0
        code[i] = 2 * int(is_tr) + int(hi_v)
    return {"code": code, **ms, "t_in": t_in, "t_out": t_out}


def regime_name(code: int) -> str:
    return REGIMES[code] if 0 <= code < len(REGIMES) else UNDEFINED


def classify(a: dict[str, np.ndarray], params: dict | None = None) -> dict:
    """Régimen de la ÚLTIMA vela: {"regime", "trend", "vol_pct", ...}. Sin datos suficientes => "indefinido"."""
    if len(a.get("c", ())) == 0:
        return {"regime": UNDEFINED, "trend": float("nan"), "vol_pct": float("nan")}
    s = classify_series(a, params)
    i = len(s["code"]) - 1

    def fl(x):
        return float(x[i]) if x[i] == x[i] else float("nan")
    return {"regime": regime_name(int(s["code"][i])), "trend": fl(s["trend"]), "vol_pct": fl(s["vol_pct"]),
            "er": fl(s["er"]), "vr": fl(s["vr"]), "t_in": fl(s["t_in"]), "t_out": fl(s["t_out"])}


def load_weights(path: Path) -> dict:
    try:
        j = json.loads(Path(path).read_text())
        return j if isinstance(j, dict) else {}
    except (OSError, ValueError):
        return {}


def _block(weights: dict, horizon: str | None) -> dict:
    if "horizontes" in weights:
        hs = weights.get("horizontes") or {}
        if horizon is None:
            return next(iter(hs.values())) if len(hs) == 1 else {}
        return hs.get(horizon, {})
    return weights


def adjust(evidences: list, regime: str, weights: dict | None, horizon: str | None = None) -> list:
    """Multiplica `weight` de cada evidencia por el multiplicador validado (detector, régimen).
    Identidad (devuelve la MISMA lista) si no hay pesos, `usar` es falso (en el archivo o en el horizonte),
    `datos_reales` es falso o el régimen es indefinido."""
    if not weights or not weights.get("usar") or not weights.get("datos_reales", False):
        return evidences
    b = _block(weights, horizon)
    if not b or not b.get("usar") or regime not in REGIMES:
        return evidences
    mult = b.get("multiplicadores", {})
    out = []
    for e in evidences:
        m = float(mult.get(e.key, {}).get(regime, 1.0))
        out.append(e if m == 1.0 else dataclasses.replace(e, weight=e.weight * m))
    return out
