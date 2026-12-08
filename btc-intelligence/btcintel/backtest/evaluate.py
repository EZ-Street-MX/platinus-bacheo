"""Validación estadística de las señales basadas en velas (las de microestructura se validan con lo grabado en vivo).

Reglas anti-sesgo:
- Sin información futura: puntaje en i usa solo velas <= i (prueba automática en tests/).
- Entrada en la APERTURA de i+1 (no al cierre de i), salida al cierre de i+h.
- Operaciones no solapadas (tras una señal se espera h velas) => observaciones independientes.
- Walk-forward: el único parámetro (umbral) se elige con datos ANTERIORES a cada bloque de prueba.
- Se reportan TODOS los bloques y horizontes, también los malos (sin selección de resultados).
- Comparación contra: dirección aleatoria (permutaciones), momentum simple, siempre-largo, buy & hold.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..bars import Bar, bars_to_arrays
from ..features import bar_evidence, compute
from ..signals import combine


def scores_for(bars: list[Bar]) -> tuple[np.ndarray, dict]:
    a = bars_to_arrays(bars)
    f = compute(a)
    sc = np.zeros(len(bars))
    for i in range(len(bars)):
        sc[i] = combine(bar_evidence(f, i))
    return sc, {"c": a["c"], "o": a["o"], "t": a["t"], "sd": f.ret_sd}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - m), min(1.0, c + m)


@dataclass
class Trades:
    idx: np.ndarray      # índice de la vela de señal
    d: np.ndarray        # dirección ±1
    net: np.ndarray      # retorno neto (fracción) tras comisiones y deslizamiento
    gross: np.ndarray


def select(score: np.ndarray, thr: float, h: int, lo: int, hi: int) -> tuple[np.ndarray, np.ndarray]:
    idx, dirs = [], []
    nxt = lo
    for i in range(lo, min(hi, len(score) - h - 1)):
        if i >= nxt and abs(score[i]) >= thr:
            idx.append(i)
            dirs.append(1 if score[i] > 0 else -1)
            nxt = i + h
    return np.array(idx, dtype=int), np.array(dirs, dtype=int)


def trade(idx: np.ndarray, d: np.ndarray, m: dict, h: int, cost: float) -> Trades:
    if len(idx) == 0:
        e = np.array([])
        return Trades(idx, d, e, e)
    ret = m["c"][idx + h] / m["o"][idx + 1] - 1
    g = d * ret
    return Trades(idx, d, g - cost, g)


def stats(tr: Trades, m: dict, h: int, k_sigma: float = 1.5) -> dict:
    n = len(tr.net)
    if n == 0:
        return {"n": 0}
    eq = np.cumsum(tr.net)                                   # suma de retornos (sin apalancamiento)
    dd = float(np.min(eq - np.maximum.accumulate(np.concatenate(([0.0], eq)))[1:]))
    c, sd = m["c"], m["sd"]
    move = c[tr.idx + h] / c[tr.idx] - 1
    thr = k_sigma * np.nan_to_num(sd[tr.idx]) * math.sqrt(h)
    big = (move * tr.d) > thr
    hit = int(np.sum(tr.gross > 0))
    lo, hi_ = wilson(hit, n)
    mu, s = float(np.mean(tr.net)), float(np.std(tr.net, ddof=1)) if n > 1 else 0.0
    return {"n": n, "acierto_dir": round(hit / n, 4), "ic95": [round(lo, 4), round(hi_, 4)],
            "precision_mov_fuerte": round(float(np.mean(big)), 4), "neto_medio_bps": round(mu * 1e4, 3),
            "neto_total_pct": round(float(eq[-1]) * 100, 3), "max_dd_pct": round(dd * 100, 3),
            "t_stat": round(mu / (s / math.sqrt(n)), 3) if s > 0 else None}


def recall_lead(score: np.ndarray, thr: float, m: dict, h: int, lo: int, hi: int, k_sigma: float = 1.5) -> dict:
    """Sensibilidad: fracción de movimientos fuertes precedidos por una señal en su dirección en las h velas previas.
    Anticipación: velas entre la señal y el inicio del movimiento."""
    c, sd = m["c"], m["sd"]
    events, caught, leads, nxt = 0, 0, [], lo + h
    for i in range(lo + h, min(hi, len(c) - h)):
        if i < nxt or not sd[i] == sd[i]:
            continue
        mv = c[i + h] / c[i] - 1
        if abs(mv) > k_sigma * sd[i] * math.sqrt(h):
            events += 1
            dd = 1 if mv > 0 else -1
            w = score[i - h:i + 1] * dd
            ok = np.where(w >= thr)[0]
            if len(ok):
                caught += 1
                leads.append(h - int(ok[0]))
            nxt = i + h
    return {"movimientos_fuertes": events, "sensibilidad": round(caught / events, 4) if events else None,
            "anticipacion_media_velas": round(float(np.mean(leads)), 2) if leads else None}


def baselines(tr: Trades, m: dict, h: int, cost: float, seeds: int = 300) -> dict:
    n = len(tr.idx)
    if n == 0:
        return {}
    rng = np.random.default_rng(12345)
    rnd = np.array([np.mean(trade(tr.idx, rng.choice((-1, 1), n), m, h, cost).net) for _ in range(seeds)])
    c = m["c"]
    mom = np.sign(c[tr.idx] - c[np.maximum(tr.idx - h, 0)]).astype(int)
    mom[mom == 0] = 1
    mu = float(np.mean(tr.net))
    return {
        "aleatorio_neto_medio_bps": round(float(np.mean(rnd)) * 1e4, 3),
        "p_valor_vs_aleatorio": round(float(np.mean(rnd >= mu)), 4),
        "momentum_neto_medio_bps": round(float(np.mean(trade(tr.idx, mom, m, h, cost).net)) * 1e4, 3),
        "siempre_largo_neto_medio_bps": round(float(np.mean(trade(tr.idx, np.ones(n, int), m, h, cost).net)) * 1e4, 3),
        "buy_hold_pct": round(float(c[-1] / c[0] - 1) * 100, 3),
    }


def walk_forward(score: np.ndarray, m: dict, h: int, cost: float, n_folds: int = 6,
                 grid=(0.15, 0.25, 0.35, 0.45, 0.55, 0.65), min_n: int = 30) -> dict:
    N = len(score)
    warm = 400
    edges = np.linspace(warm, N, n_folds + 2).astype(int)   # primer bloque solo entrena
    folds, oos_idx, oos_d = [], [], []
    for k in range(1, len(edges) - 1):
        tr_lo, tr_hi, te_lo, te_hi = warm, edges[k], edges[k], edges[k + 1]
        best, best_mu = None, -1e9
        for thr in grid:
            i, d = select(score, thr, h, tr_lo, tr_hi)
            if len(i) < min_n:
                continue
            mu = float(np.mean(trade(i, d, m, h, cost).net))
            if mu > best_mu:
                best, best_mu = thr, mu
        if best is None:
            folds.append({"bloque": k, "umbral": None, "nota": "sin señales suficientes en entrenamiento"})
            continue
        i, d = select(score, best, h, te_lo, te_hi)
        t = trade(i, d, m, h, cost)
        folds.append({"bloque": k, "umbral": best, "entreno_neto_medio_bps": round(best_mu * 1e4, 3),
                      "prueba": stats(t, m, h), "inicio": int(m["t"][te_lo]), "fin": int(m["t"][te_hi - 1])})
        oos_idx.append(i)
        oos_d.append(d)
    if oos_idx:
        I, D = np.concatenate(oos_idx), np.concatenate(oos_d)
        t = trade(I, D, m, h, cost)
        agg = {"fuera_de_muestra": stats(t, m, h), "comparacion": baselines(t, m, h, cost)}
    else:
        agg = {"fuera_de_muestra": {"n": 0}}
    return {"bloques": folds, **agg}


def calibration(score: np.ndarray, m: dict, h: int, lo: int, buckets=((15, 30), (30, 45), (45, 60), (60, 101))) -> list[dict]:
    """Tasa de acierto de dirección por intensidad, con muestras NO solapadas y solo desde `lo` (fuera de muestra)."""
    out = []
    for blo, bhi in buckets:
        i, d = select(np.where((np.abs(score) * 100 >= blo) & (np.abs(score) * 100 < bhi), score, 0.0), 1e-9, h, lo, len(score))
        if len(i) == 0:
            out.append({"lo": blo, "hi": bhi, "n": 0})
            continue
        ret = m["c"][i + h] / m["o"][i + 1] - 1
        k = int(np.sum(ret * d > 0))
        a, b = wilson(k, len(i))
        out.append({"lo": blo, "hi": bhi, "n": int(len(i)), "hit": round(k / len(i), 4), "ci_lo": round(a, 4), "ci_hi": round(b, 4)})
    return out
