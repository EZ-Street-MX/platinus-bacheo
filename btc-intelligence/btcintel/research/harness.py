"""Arnés de evaluación con triple barrera (tp, stop, tiempo) sobre velas de 1m. Sin lookahead, con costos.

Convenciones: la señal se evalúa al cierre de una vela de 1h (t = múltiplo de 1h, solo datos con cierre <= t); la entrada es
a mercado en la apertura de la primera vela de 1m con t_apertura >= t. Stop/tp se expresan como distancias relativas a la
entrada propuesta por el candidato y se aplican al precio de fill. Si stop y tp caen en la misma vela de 1m, gana el stop
(conservador). Una posición a la vez; `min_flip_h` impide invertir la dirección justo tras cerrar una operación.
Costos: `cost` por lado (fee taker + slippage) en fracción del precio; el R neto resta 2*cost/stop_dist.
"""
from __future__ import annotations

import numpy as np

from ..bars import Bar, bars_to_arrays, resample

H_MS = 3_600_000
H4_MS = 4 * H_MS
DAY_MS = 86_400_000
FEE_TAKER = 0.0005   # 0.05 % por lado (Binance USD-M taker, nivel base)
SLIP = 0.0001        # 0.01 % por lado, supuesto explícito (no medido)
COST = FEE_TAKER + SLIP
FEE_MAKER = 0.0002   # 0.02 % por lado (Binance USD-M maker, nivel base); sin slippage (supuesto optimista, ver docs)
SP_MIN, SP_MAX = 0.003, 0.03


class Market:
    """Velas 1m crudas + remuestreos 1h/4h (arreglos numpy)."""

    def __init__(self, bars1m: list[Bar]):
        self.bars = bars1m
        self.a1 = bars_to_arrays(bars1m)
        self.ah = bars_to_arrays(resample(bars1m, H_MS))
        self.a4 = bars_to_arrays(resample(bars1m, H4_MS))

    def n_closed_1h(self, t: int) -> int:
        return int(np.searchsorted(self.ah["t"] + H_MS, t, side="right"))

    def n_closed_4h(self, t: int) -> int:
        return int(np.searchsorted(self.a4["t"] + H4_MS, t, side="right"))


def synthetic_1m(days: int = 120, seed: int = 3, drift: float = 0.0) -> list[Bar]:
    """Paseo aleatorio puro (sin estructura explotable) para validar la mecánica. Resultados sin valor real."""
    rng = np.random.default_rng(seed)
    n = days * 1440
    r = drift + rng.normal(0, 7e-4, n)
    c = 60_000 * np.exp(np.cumsum(r))
    o = np.concatenate(([60_000.0], c[:-1]))
    w = np.abs(rng.normal(0, 3e-4, (2, n)))
    h, l = np.maximum(o, c) * (1 + w[0]), np.minimum(o, c) * (1 - w[1])
    v = rng.uniform(5, 15, n)
    bv = v * np.clip(0.5 + 30 * r + rng.normal(0, 0.1, n), 0.02, 0.98)   # delta contemporáneo, no predictivo
    t0 = 1_700_000_000_000 - 1_700_000_000_000 % DAY_MS
    return [Bar(int(t0 + k * 60_000), float(o[k]), float(h[k]), float(l[k]), float(c[k]), float(v[k]), float(bv[k]))
            for k in range(n)]


def limit_fill(m: Market, t: int, d: int, limit_px: float, n_bars: int, tick: float = 0.0) -> int | None:
    """Entrada límite: índice 1m (en m.a1) de la primera vela con t_apertura >= t, dentro de `n_bars` velas, cuyo rango CRUZA el límite
    (long: low < limit; short: high > limit; toque estricto, conservador). None si expira sin fill. El costo es maker (FEE_MAKER).
    tick > 0: trade-through, exige cruzar >= 1 tick adicional (long: low <= limit - tick; short: high >= limit + tick)."""
    a = m.a1
    j0 = int(np.searchsorted(a["t"], t, side="left"))
    j1 = min(j0 + n_bars, len(a["t"]))
    if j0 >= j1:
        return None
    if tick > 0:
        eps = tick * 1e-9   # tolerancia de coma flotante
        hit = (a["l"][j0:j1] <= limit_px - tick + eps) if d > 0 else (a["h"][j0:j1] >= limit_px + tick - eps)
    else:
        hit = (a["l"][j0:j1] < limit_px) if d > 0 else (a["h"][j0:j1] > limit_px)
    return j0 + int(np.argmax(hit)) if hit.any() else None


def sim(m: Market, t: int, d: int, sp: float, tpp: float, horizon_h: int = 48, cost: float = COST) -> dict | None:
    """Simula una operación d (+1/-1) decidida en t. sp/tpp: distancias relativas de stop/tp. None si no hay datos."""
    a = m.a1
    j0 = int(np.searchsorted(a["t"], t, side="left"))
    if j0 >= len(a["t"]) - 1:
        return None
    j1 = min(j0 + horizon_h * 60, len(a["t"]))
    fill = float(a["o"][j0])
    h, l = a["h"][j0:j1], a["l"][j0:j1]
    stop, tp = fill * (1 - d * sp), fill * (1 + d * tpp)
    hs = (l <= stop) if d > 0 else (h >= stop)
    ht = (h >= tp) if d > 0 else (l <= tp)
    i_s = int(np.argmax(hs)) if hs.any() else 10**9
    i_t = int(np.argmax(ht)) if ht.any() else 10**9
    if i_s == i_t == 10**9:
        kind, k, px = "time", len(h) - 1, float(a["c"][j1 - 1])
    elif i_s <= i_t:
        kind, k, px = "stop", i_s, stop
    else:
        kind, k, px = "tp", i_t, tp
    gross = d * (px / fill - 1)
    net = gross - 2 * cost
    return {"t": int(t), "d": d, "fill": fill, "sp": sp, "tpp": tpp, "kind": kind, "j_exit": j0 + k,
            "t_exit": int(a["t"][j0 + k]), "net_pct": net, "net_r": net / sp, "gross_r": gross / sp}


def run_candidate(m: Market, cand, rr: float | None = None, horizon_h: int = 48, cost: float = COST,
                  min_flip_h: int = 12, warmup_h: int = 24 * 30, flip: bool = False) -> list[dict]:
    """Recorre las horas, pide señal(t) y simula. rr: fuerza tp = rr*stop (None = el del candidato).
    flip=True invierte la dirección de cada señal (mismo timing y distancias; control)."""
    th = m.ah["t"]
    trades: list[dict] = []
    busy, last_d, last_exit = 0, 0, 0
    for i in range(warmup_h, len(th)):
        t = int(th[i]) + H_MS
        if t <= busy:
            continue
        s = cand.señal(t)
        if not s:
            continue
        d = int(s["dir"])
        e, st, tp = float(s["entry"]), float(s["stop"]), float(s["tp"])
        sp, tpp = abs(e - st) / e, abs(tp - e) / e
        if not (SP_MIN <= sp <= SP_MAX) or (st - e) * d >= 0 or (tp - e) * d <= 0:
            continue
        if rr is not None:
            tpp = rr * sp
        if last_d and d != last_d and t - last_exit < min_flip_h * H_MS:
            continue
        r = sim(m, t, -d if flip else d, sp, tpp, horizon_h, cost)
        if r is None:
            continue
        trades.append(r)
        busy, last_d, last_exit = r["t_exit"], d, r["t_exit"]
    return trades


def metrics(trades: list[dict], span_days: float) -> dict:
    n = len(trades)
    if n == 0:
        return {"n": 0, "trades_semana": 0.0}
    r = np.array([x["net_r"] for x in trades])
    p = np.array([x["net_pct"] for x in trades])
    kinds = [x["kind"] for x in trades]
    cum = np.cumsum(r)
    dd = float(np.max(np.maximum.accumulate(np.concatenate(([0.0], cum)))[1:] - cum))
    ds = [x["d"] for x in trades]
    chg = sum(1 for a, b in zip(ds, ds[1:]) if a != b)
    sd = float(r.std(ddof=1)) if n > 1 else float("nan")
    return {"n": n, "trades_semana": round(n / (span_days / 7), 2), "pct_tp": round(kinds.count("tp") / n, 3),
            "pct_stop": round(kinds.count("stop") / n, 3), "pct_tiempo": round(kinds.count("time") / n, 3),
            "exp_r_neta": round(float(r.mean()), 4), "exp_pct_neta": round(float(p.mean()) * 100, 4),
            "t_stat": round(float(r.mean() / (sd / np.sqrt(n))), 2) if sd and sd == sd and sd > 0 else None,
            "max_dd_r": round(dd, 2), "cambios_dir_dia": round(chg / span_days, 3),
            "horas_mediana_en_trade": round(float(np.median([(x["t_exit"] - x["t"]) / H_MS for x in trades])), 2)}


def month_of(t_ms: int) -> str:
    return np.datetime_as_string(np.datetime64(int(t_ms), "ms"), unit="M")


def permutation_test(m: Market, trades: list[dict], horizon_h: int, cost: float = COST, n_perm: int = 2000, seed: int = 0) -> dict:
    """Mantiene timing y distancias; sortea la dirección de cada trade (50/50). p = P(R medio azar >= R medio real).
    También devuelve 'siempre long' con las mismas distancias."""
    if not trades:
        return {"p_azar": None}
    alt = [sim(m, x["t"], -x["d"], x["sp"], x["tpp"], horizon_h, cost) or x for x in trades]
    ra = np.array([x["net_r"] for x in trades])
    rf = np.array([x["net_r"] for x in alt])
    rng = np.random.default_rng(seed)
    pick = rng.random((n_perm, len(ra))) < 0.5
    means = np.where(pick, ra, rf).mean(axis=1)
    longs = np.array([x["net_r"] if x["d"] > 0 else y["net_r"] for x, y in zip(trades, alt)])
    return {"p_azar": round(float((np.sum(means >= ra.mean()) + 1) / (n_perm + 1)), 4),
            "azar_r_medio": round(float(means.mean()), 4), "azar_p95": round(float(np.percentile(means, 95)), 4),
            "siempre_long_exp_r": round(float(longs.mean()), 4),
            "exp_r_real": round(float(ra.mean()), 4), "exp_r_invertida": round(float(rf.mean()), 4)}


def walk_forward(m: Market, cand, grid: list[tuple[float | None, int]], cost: float = COST, min_train: int = 15,
                 min_train_months: int = 2) -> dict:
    """Walk-forward por meses: para cada mes M se elige la config (rr, horizonte) con mejor R neto usando SOLO trades
    cerrados antes de M (>= min_train), y se evalúa en M. Devuelve el conjunto OOS concatenado y su desglose mensual."""
    runs = {g: run_candidate(m, cand, rr=g[0], horizon_h=g[1], cost=cost) for g in grid}
    months = sorted({month_of(x["t"]) for tr in runs.values() for x in tr})
    oos: list[dict] = []
    por_mes = []
    for k, mo in enumerate(months):
        if k < min_train_months:
            continue
        start = int(np.datetime64(mo, "ms").astype(np.int64))
        best, bv = None, -1e9
        for g, tr in runs.items():
            tt = [x["net_r"] for x in tr if x["t_exit"] < start]
            if len(tt) >= min_train and np.mean(tt) > bv:
                best, bv = g, float(np.mean(tt))
        if best is None:
            continue
        cur = [x for x in runs[best] if month_of(x["t"]) == mo]
        oos += cur
        por_mes.append({"mes": mo, "config": list(best), "n": len(cur),
                        "exp_r": round(float(np.mean([x["net_r"] for x in cur])), 3) if cur else None})
    days = max(1.0, len(por_mes) * 30.4)
    return {"oos": metrics(oos, days), "por_mes": por_mes,
            "meses_positivos": sum(1 for x in por_mes if x["exp_r"] is not None and x["exp_r"] > 0), "meses_oos": len(por_mes)}
