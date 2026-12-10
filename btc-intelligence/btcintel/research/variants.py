"""Variantes pre-registradas (ver docs/research/variantes.md) sobre los candidatos A, B, D del arnés.

Ataca costos (entrada límite maker, tp límite), salida (chandelier vs tp fijo, stop en ATR), filtro de régimen (Kaufman ER +
TSMOM 4h/1d coincidentes + horas de baja liquidez) y horizonte (señales cada 4h/24h). Una posición a la vez, sin lookahead:
señal al cierre de 1h, entrada en la primera vela 1m >= t. Reglas conservadoras: límite solo se llena si el precio CRUZA el límite;
en la vela de fill se evalúa el stop pero no el tp; los stops se llenan al peor entre stop y apertura (gap); stop/tp en la misma
vela gana el stop. Costos: taker+slip (COST) en mercado/stop/tiempo/trailing; maker (FEE_MAKER) en entrada límite y tp límite.
python -m btcintel.research.variants --months 2025-12 ... -> data/variants_report.json
"""
from __future__ import annotations

import argparse
import json
import math
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from ..config import ROOT
from .candidates import A_TendenciaRetroceso, B_RupturaRango24h, D_SetupActual
from .harness import COST, FEE_MAKER, H_MS, SP_MAX, SP_MIN, Market, limit_fill, metrics, month_of

LOW_LIQ_HOURS_UTC = range(3, 8)   # prior: sesión asiática tardía / pre-Europa, menor volumen típico de BTC


@dataclass(frozen=True)
class V:
    nombre: str
    limit: bool = False          # entrada límite en retroceso
    pb_atr: float = 0.3          # retroceso del límite en ATR(1h)
    expire_min: int = 120        # velas 1m de vida de la orden
    stop_atr: float | None = None  # None = stop del candidato
    rr: float | None = 2.0       # tp fijo = rr * stop (None = sin tp)
    trail_atr: float | None = None  # chandelier: stop = máx/mín desde fill -/+ trail_atr*ATR (nunca retrocede)
    horizon_h: int = 48
    regime: bool = False
    hours: bool = False
    tick: float = 0.0            # >0: fill límite solo con trade-through de >= 1 tick (0 = toque estricto, comportamiento previo)
    every_h: int = 1             # solo se evalúan señales en múltiplos de every_h (horas UTC)


VARIANTES = [
    V("V0_base_mercado_rr2"),
    V("V1_limite_rr2_tpmaker", limit=True),
    V("V2_stopATR2_rr3_72h", stop_atr=2.0, rr=3.0, horizon_h=72),
    V("V3_chandelier3_stop2_96h", stop_atr=2.0, rr=None, trail_atr=3.0, horizon_h=96),
    V("V4_limite_chandelier", limit=True, stop_atr=2.0, rr=None, trail_atr=3.0, horizon_h=96),
    V("V5_regimen_rr2", regime=True),
    V("V6_regimen_chandelier", regime=True, stop_atr=2.0, rr=None, trail_atr=3.0, horizon_h=96),
    V("V7_regimen_limite_chandelier", regime=True, limit=True, stop_atr=2.0, rr=None, trail_atr=3.0, horizon_h=96),
    V("V8_4h_regimen_chandelier", regime=True, every_h=4, stop_atr=3.0, rr=None, trail_atr=4.0, horizon_h=120),
    V("V9_1d_regimen_chandelier", regime=True, every_h=24, stop_atr=3.0, rr=None, trail_atr=4.0, horizon_h=120),
    V("V10_regimen_horas_rr2", regime=True, hours=True),
]


def regimen_ok(m: Market, i: int, d: int, er_min: float = 0.30) -> bool:
    """i = nº velas 1h cerradas. Eficiencia de Kaufman 24h >= er_min y TSMOM 4h y 1d (retorno de cierre) ambos con signo d."""
    c, k = m.ah["c"], i - 1
    if k < 25:
        return False
    seg = c[k - 24:k + 1]
    path = float(np.abs(np.diff(seg)).sum())
    er = abs(float(seg[-1] - seg[0])) / path if path > 0 else 0.0
    return bool(er >= er_min and d * (c[k] - c[k - 4]) > 0 and d * (c[k] - c[k - 24]) > 0)


def sim_v(m: Market, t: int, d: int, entry: float, sp: float, atr_abs: float, v: V) -> dict | None:
    """Simula una operación. entry = precio de referencia de la señal. None si no hay datos; dict con unfilled=True si el límite expira."""
    a = m.a1
    n = len(a["t"])
    j0 = int(np.searchsorted(a["t"], t, side="left"))
    if j0 >= n - 1:
        return None
    if v.limit:
        lim = entry - d * v.pb_atr * atr_abs
        jf = limit_fill(m, t, d, lim, v.expire_min, v.tick)
        if jf is None:
            return {"unfilled": True, "t_end": int(t + v.expire_min * 60_000)}
        fill, s0, c_in = lim, jf, FEE_MAKER
    else:
        fill, s0, c_in = float(a["o"][j0]), j0, COST
    j1 = min(s0 + v.horizon_h * 60, n)
    o, h, l = a["o"][s0:j1], a["h"][s0:j1].copy(), a["l"][s0:j1].copy()
    stop0 = fill * (1 - d * sp)
    stop = np.full(len(h), stop0)
    if v.trail_atr:
        ta = v.trail_atr * atr_abs
        if v.limit:                       # el extremo de la vela de fill es anterior al fill: no cuenta para el trailing
            if d > 0:
                h[0] = fill
            else:
                l[0] = fill
        if d > 0:
            run = np.concatenate(([-np.inf], np.maximum.accumulate(h)[:-1]))
            stop = np.maximum(stop0, run - ta)
        else:
            run = np.concatenate(([np.inf], np.minimum.accumulate(l)[:-1]))
            stop = np.minimum(stop0, run + ta)
        h, l = (a["h"][s0:j1], a["l"][s0:j1])
    hs = (l <= stop) if d > 0 else (h >= stop)
    i_s = int(np.argmax(hs)) if hs.any() else 10**9
    i_t = 10**9
    tp = None
    if v.rr:
        tp = fill * (1 + d * v.rr * sp)
        ht = (h >= tp) if d > 0 else (l <= tp)
        if v.limit:
            ht[0] = False
        i_t = int(np.argmax(ht)) if ht.any() else 10**9
    if i_s == i_t == 10**9:
        kind, k, px, c_out = "time", len(h) - 1, float(a["c"][j1 - 1]), COST
    elif i_s <= i_t:
        kind, k, c_out = "stop", i_s, COST
        px = min(float(stop[i_s]), float(o[i_s])) if d > 0 else max(float(stop[i_s]), float(o[i_s]))
    else:
        kind, k, px, c_out = "tp", i_t, tp, FEE_MAKER   # tp como orden límite en el libro
    net = d * (px / fill - 1) - c_in - c_out
    return {"unfilled": False, "t": int(t), "d": d, "fill": fill, "sp": sp, "kind": kind, "t_exit": int(a["t"][s0 + k]),
            "entry": entry, "atr": atr_abs, "net_pct": net, "net_r": net / sp, "gross_r": d * (px / fill - 1) / sp}


def run_v(m: Market, cand, v: V, warmup_h: int = 24 * 30, min_flip_h: int = 12) -> tuple[list[dict], int]:
    """Devuelve (trades, nº de señales con límite sin fill)."""
    th = m.ah["t"]
    trades: list[dict] = []
    busy, last_d, last_exit, unfilled = 0, 0, 0, 0
    for i in range(warmup_h, len(th)):
        t = int(th[i]) + H_MS
        if t <= busy or (t // H_MS) % v.every_h:
            continue
        if v.hours and ((t // H_MS) % 24) in LOW_LIQ_HOURS_UTC:
            continue
        s = cand.señal(t)
        if not s:
            continue
        d, e, st = int(s["dir"]), float(s["entry"]), float(s["stop"])
        ni = m.n_closed_1h(t)
        atr = float(cand.atr[ni - 1])
        if not atr == atr:
            continue
        sp = v.stop_atr * atr / e if v.stop_atr else abs(e - st) / e
        if not (SP_MIN <= sp <= SP_MAX) or (not v.stop_atr and (st - e) * d >= 0):
            continue
        if v.regime and not regimen_ok(m, ni, d):
            continue
        if last_d and d != last_d and t - last_exit < min_flip_h * H_MS:
            continue
        r = sim_v(m, t, d, e, sp, atr, v)
        if r is None:
            continue
        if r["unfilled"]:
            unfilled += 1
            busy = r["t_end"]
            continue
        trades.append(r)
        busy, last_d, last_exit = r["t_exit"], d, r["t_exit"]
    return trades, unfilled


def p_one_sided(r: list[float]) -> float | None:
    """p unilateral (H0: exp R <= 0) con aproximación normal de la t; None si n < 20."""
    x = np.asarray(r, float)
    if len(x) < 20 or x.std(ddof=1) == 0:
        return None
    t = x.mean() / (x.std(ddof=1) / math.sqrt(len(x)))
    return float(0.5 * math.erfc(t / math.sqrt(2)))


def wf_select(runs: dict[str, list[dict]], min_train: int = 15, min_train_months: int = 2) -> dict:
    """Walk-forward mensual: en cada mes M elige la variante con mejor R medio con trades cerrados antes de M (>= min_train)."""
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
        por_mes.append({"mes": mo, "variante": best, "n": len(cur),
                        "exp_r": round(float(np.mean([x["net_r"] for x in cur])), 3) if cur else None})
    return {"oos": metrics(oos, max(1.0, len(por_mes) * 30.4)), "p_unilateral": p_one_sided([x["net_r"] for x in oos]),
            "por_mes": por_mes, "meses_positivos": sum(1 for x in por_mes if x["exp_r"] is not None and x["exp_r"] > 0),
            "meses_oos": len(por_mes)}


def run(bars1m, real: bool, cands: list | None = None) -> dict:
    m = Market(bars1m)
    span = (bars1m[-1].t - bars1m[0].t) / 86_400_000
    cs = cands or [A_TendenciaRetroceso(m), B_RupturaRango24h(m), D_SetupActual(m)]
    n_cfg = len(cs) * len(VARIANTES)
    k_total = n_cfg + len(cs)   # + los selectores walk-forward
    alpha = 0.05 / k_total
    out = {"datos_reales": bool(real), "dias": round(span, 1), "configuraciones_probadas": n_cfg, "pruebas_totales_bonferroni": k_total,
           "alpha_corregido": round(alpha, 5), "t": int(time.time()), "costos": {"taker_slip": COST, "maker": FEE_MAKER},
           "candidatos": {}}
    mid = int(bars1m[0].t + (bars1m[-1].t - bars1m[0].t) / 2)
    for c in cs:
        runs, tabla = {}, {}
        for v in VARIANTES:
            tr, unf = run_v(m, c, v)
            runs[v.nombre] = tr
            r = [x["net_r"] for x in tr]
            h2 = [x["net_r"] for x in tr if x["t"] >= mid]
            p = p_one_sided(r)
            g = metrics(tr, max(1.0, span - 30))
            tabla[v.nombre] = {**g, "cfg": asdict(v), "sin_fill": unf, "p_unilateral": p,
                               "pasa_bonferroni": bool(p is not None and p < alpha and g.get("exp_r_neta", 0) > 0 and len(tr) >= 100),
                               "n_2a_mitad": len(h2), "exp_r_2a_mitad": round(float(np.mean(h2)), 4) if h2 else None}
        wf = wf_select(runs)
        wf["pasa_bonferroni"] = bool(wf["p_unilateral"] is not None and wf["p_unilateral"] < alpha and
                                     wf["oos"].get("exp_r_neta", 0) > 0 and wf["oos"].get("n", 0) >= 100)
        out["candidatos"][c.nombre] = {"variantes": tabla, "walk_forward": wf}
    return out


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(prog="btcintel.research.variants")
    ap.add_argument("--months", nargs="*", default=[])
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--days", type=int, default=120)
    ap.add_argument("--out", default=str(ROOT / "data" / "variants_report.json"))
    a = ap.parse_args(argv)
    if a.synthetic:
        from .harness import synthetic_1m
        bars, real = synthetic_1m(a.days, 6), False
    elif a.months:
        from ..backtest.data import load_klines
        bars, real = load_klines(a.symbol, "1m", a.months), True
    else:
        ap.error("indica --months o --synthetic")
    rep = run(bars, real)
    p = Path(a.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rep, indent=1, ensure_ascii=False))
    for cn, cv in rep["candidatos"].items():
        for vn, g in cv["variantes"].items():
            print(f"{cn[:1]} {vn}: n={g.get('n')} expR={g.get('exp_r_neta')} p={g['p_unilateral'] and round(g['p_unilateral'], 3)} "
                  f"2a_mitad={g['exp_r_2a_mitad']} pasa={g['pasa_bonferroni']}")
        w = cv["walk_forward"]
        print(f"{cn[:1]} WF: n={w['oos'].get('n')} expR_oos={w['oos'].get('exp_r_neta')} p={w['p_unilateral']} pasa={w['pasa_bonferroni']}")
    print("configs", rep["configuraciones_probadas"], "alpha", rep["alpha_corregido"], "->", p)
    return rep


if __name__ == "__main__":
    main()
