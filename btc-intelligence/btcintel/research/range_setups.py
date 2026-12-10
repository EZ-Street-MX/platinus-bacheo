"""Rango aplicado a setups (pre-registro: docs/research/rango_setups.md). Candidato D + filtros/stops con rangecast walk-forward.
python -m btcintel.research.range_setups [--symbols BTCUSDT ETHUSDT] [--perm 20000] -> data/range_setups.json"""
from __future__ import annotations

import argparse
import json
import math
import time
from dataclasses import replace
from pathlib import Path

import numpy as np

from .. import rangecast as rc
from .. import volmodel as vm
from ..config import ROOT
from .harness import H_MS, SP_MAX, SP_MIN, Market
from .variants import V, p_one_sided, sim_v

ALPHA = 0.05 / 3
TICKS = {"BTCUSDT": 0.1, "ETHUSDT": 0.01}
BASE = V("D_rango_base", limit=True, pb_atr=0.3, expire_min=120, stop_atr=None, rr=2.0, horizon_h=48)
ARMS = ("control", "H1", "H2", "H3")
H1_Q = 1            # índice del cuantil 50 % en rc.QS
H2_Q = 2            # índice del cuantil 90 % del extremo adverso (= nivel de cola 10 %)


class RangeWF:
    """Modelo de rango walk-forward para un horizonte: lookup(t) -> (sigma, qU[3], qD[3]) causal, o None."""

    def __init__(self, blk: dict, h: int, start_months: int = 18, refit_days: int = 90):
        self.t, self.h = blk["t"], h
        n = len(self.t)
        self.sig = np.full(n, np.nan)
        self.qU = np.full((n, 3), np.nan)
        self.qD = np.full((n, 3), np.nan)
        ds = rc.dataset(blk, h)
        X = vm.har_features(blk["rv"])
        o = ds["o"]
        day = 86_400_000
        b = self.t[0] + start_months * 30 * day
        step = refit_days * day
        self.first = None
        while b <= self.t[-1]:
            keep = self.t[o + h] + vm.BLOCK_MS <= b          # futuro del origen ya cerrado antes del refit
            sub = {k: (v[keep] if isinstance(v, np.ndarray) else v) for k, v in ds.items()}
            m = rc.fit(sub)
            if m is not None:
                if self.first is None:
                    self.first = b
                ks = np.where((self.t >= b) & (self.t < b + step))[0]
                ok = np.isfinite(X[ks]).all(1)
                ks = ks[ok]
                s = np.sqrt(vm.har_pred(X[ks], m) * h)
                self.sig[ks] = s
                self.qU[ks] = np.asarray(m["q"]["U"])[None, :]
                self.qD[ks] = np.asarray(m["q"]["D"])[None, :]
            b += step

    def lookup(self, t_sig: int):
        k = int(np.searchsorted(self.t, t_sig - vm.BLOCK_MS))
        if k >= len(self.t) or self.t[k] != t_sig - vm.BLOCK_MS or not np.isfinite(self.sig[k]):
            return None
        return float(self.sig[k]), self.qU[k], self.qD[k]


def h1_ok(d: int, px: float, tp: float, sig24: float, qU, qD) -> bool:
    """True si tp1 es alcanzable (no supera el cuantil 50 % del extremo previsto a 24 h)."""
    lim = px * math.exp(sig24 * qU[H1_Q]) if d > 0 else px * math.exp(-sig24 * qD[H1_Q])
    return tp <= lim if d > 0 else tp >= lim


def h2_stop(d: int, px: float, stop: float, sig1: float, qU, qD) -> float:
    """Stop alejado hasta el nivel de cola 10 % del extremo adverso a 1 h, si estaba más cerca."""
    if d > 0:
        return min(stop, px * math.exp(-sig1 * qD[H2_Q]))
    return max(stop, px * math.exp(sig1 * qU[H2_Q]))


def run_arm(m: Market, cand, arm: str, w1: RangeWF, w24: RangeWF, v0: V, warmup_h: int = 24 * 30, min_flip_h: int = 12) -> dict:
    th = m.ah["t"]
    trades, busy, last_d, last_exit, unfilled, descartes = [], 0, 0, 0, 0, 0
    for i in range(warmup_h, len(th)):
        t = int(th[i]) + H_MS
        if t <= busy:
            continue
        a1, a24 = w1.lookup(t), w24.lookup(t)
        if a1 is None or a24 is None:
            continue
        s = cand.señal(t)
        if not s:
            continue
        d, e, st, tp = int(s["dir"]), float(s["entry"]), float(s["stop"]), float(s["tp"])
        ni = m.n_closed_1h(t)
        atr = float(cand.atr[ni - 1])
        if not atr == atr or (st - e) * d >= 0 or (tp - e) * d <= 0:
            continue
        if not (SP_MIN <= abs(e - st) / e <= SP_MAX):
            continue
        if arm in ("H1", "H3") and not h1_ok(d, e, tp, a24[0], a24[1], a24[2]):
            descartes += 1
            continue
        if arm in ("H2", "H3"):
            st = h2_stop(d, e, st, a1[0], a1[1], a1[2])
        sp = abs(e - st) / e
        if sp > SP_MAX:
            descartes += 1
            continue
        if last_d and d != last_d and t - last_exit < min_flip_h * H_MS:
            continue
        v = replace(v0, rr=abs(tp - e) / e / sp)
        r = sim_v(m, t, d, e, sp, atr, v)
        if r is None:
            continue
        if r["unfilled"]:
            unfilled += 1
            busy = r["t_end"]
            continue
        r["v"] = v
        trades.append(r)
        busy, last_d, last_exit = r["t_exit"], d, r["t_exit"]
    return {"trades": trades, "sin_fill": unfilled, "descartes": descartes}


def year_of(t_ms: int) -> int:
    return int(np.datetime_as_string(np.datetime64(int(t_ms), "ms"), unit="Y"))


def mirror_r(m: Market, trades: list[dict]) -> np.ndarray:
    out = []
    for x in trades:
        alt = sim_v(m, x["t"], -x["d"], x["entry"], x["sp"], x["atr"], x["v"])
        out.append(0.0 if alt is None or alt["unfilled"] else alt["net_r"])
    return np.array(out)


def perm_p(ra: np.ndarray, rf: np.ndarray, n_perm: int = 20000, seed: int = 0) -> float | None:
    if len(ra) < 2:
        return None
    pick = np.random.default_rng(seed).random((n_perm, len(ra))) < 0.5
    means = np.where(pick, ra, rf).mean(axis=1)
    return float((np.sum(means >= ra.mean()) + 1) / (n_perm + 1))


def stats(trades: list[dict], ra=None, rf=None, n_perm: int = 20000) -> dict:
    r = np.array([x["net_r"] for x in trades])
    if len(r) == 0:
        return {"n": 0}
    yrs = {}
    for x in trades:
        yrs.setdefault(year_of(x["t"]), []).append(x["net_r"])
    por = {y: {"n": len(v), "exp_r": round(float(np.mean(v)), 4)} for y, v in sorted(yrs.items())}
    big = [y for y in por.values() if y["n"] >= 10]
    sd = float(r.std(ddof=1)) if len(r) > 1 else 0.0
    return {"n": len(r), "exp_r_neta": round(float(r.mean()), 4), "t_stat": round(float(r.mean() / (sd / math.sqrt(len(r)))), 2) if sd > 0 else None,
            "p_t": p_one_sided(list(r)), "p_perm": perm_p(ra, rf, n_perm) if ra is not None else None, "por_anio": por,
            "anios_pos": f"{sum(1 for y in big if y['exp_r'] > 0)}/{len(big)}"}


def decide(rep: dict) -> dict:
    """rep['agrupado'][arm] y rep['por_simbolo'][sym][arm]. Pasa según el criterio pre-registrado."""
    out = {}
    for arm in ("H1", "H2", "H3"):
        g = rep["agrupado"][arm]
        why = []
        if not g.get("n") or g.get("exp_r_neta", 0) <= 0:
            why.append("exp R <= 0")
        for k in ("p_t", "p_perm"):
            if g.get(k) is None or g[k] >= ALPHA:
                why.append(f"{k}={g.get(k) and round(g[k], 4)} >= {ALPHA:.4f}")
        for sym, d in rep["por_simbolo"].items():
            if d[arm].get("exp_r_neta", 0) <= 0 or not d[arm].get("n"):
                why.append(f"{sym} exp R <= 0")
        pos, tot = (int(x) for x in g.get("anios_pos", "0/0").split("/"))
        if tot == 0 or pos <= tot / 2:
            why.append(f"años positivos {pos}/{tot}")
        out[arm] = {"pasa": not why, "motivo": "; ".join(why) or "pasa criterio pre-registrado"}
    return out


def run_symbol(symbol: str, months: list[str] | None = None, n_perm: int = 20000, bars1m=None, blk_bars=None) -> dict:
    from .candidates import D_SetupActual
    from .range_bt import load_bars
    if bars1m is None:
        from ..backtest.data import load_klines
        from .confirm import available_months
        bars1m = load_klines(symbol, "1m", months or available_months(symbol))
    blk = rc.blocks(blk_bars if blk_bars is not None else load_bars(symbol))
    w1, w24 = RangeWF(blk, rc.HORIZONS["1h"]), RangeWF(blk, rc.HORIZONS["24h"])
    m = Market(bars1m)
    cand = D_SetupActual(m)
    v0 = replace(BASE, tick=TICKS.get(symbol, 0.0))
    res = {"arms": {}, "_trades": {}}
    for arm in ARMS:
        r = run_arm(m, cand, arm, w1, w24, v0)
        ra = np.array([x["net_r"] for x in r["trades"]])
        rf = mirror_r(m, r["trades"])
        res["_trades"][arm] = (r["trades"], ra, rf)
        res["arms"][arm] = {**stats(r["trades"], ra, rf, n_perm), "sin_fill": r["sin_fill"], "descartes": r["descartes"]}
    return res


def pool(per_sym: dict, n_perm: int) -> dict:
    out = {}
    for arm in ARMS:
        tr, ra, rf = [], [], []
        for d in per_sym.values():
            t, a, f = d["_trades"][arm]
            tr += t
            ra.append(a)
            rf.append(f)
        out[arm] = stats(tr, np.concatenate(ra), np.concatenate(rf), n_perm)
    return out


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(prog="btcintel.research.range_setups")
    ap.add_argument("--symbols", nargs="*", default=["BTCUSDT", "ETHUSDT"])
    ap.add_argument("--perm", type=int, default=20000)
    ap.add_argument("--out", default=str(ROOT / "data" / "range_setups.json"))
    a = ap.parse_args(argv)
    per = {s: run_symbol(s, n_perm=a.perm) for s in a.symbols}
    rep = {"alpha": ALPHA, "datos_reales": True, "generado": int(time.time()), "base": BASE.nombre,
           "por_simbolo": {s: d["arms"] for s, d in per.items()}, "agrupado": pool(per, a.perm)}
    rep["decision"] = decide(rep)
    rep["usar"] = any(x["pasa"] for x in rep["decision"].values())
    rep["modo"] = next((k for k in ("H3", "H1", "H2") if rep["decision"][k]["pasa"]), None)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(rep, indent=1, ensure_ascii=False))
    for arm in ARMS:
        g = rep["agrupado"][arm]
        print(f"AGR {arm}: n={g.get('n')} expR={g.get('exp_r_neta')} t={g.get('t_stat')} p_t={g.get('p_t')} p_perm={g.get('p_perm')} años+={g.get('anios_pos')}")
        for s in per:
            x = rep["por_simbolo"][s][arm]
            print(f"  {s}: n={x.get('n')} expR={x.get('exp_r_neta')} sin_fill={x['sin_fill']} desc={x['descartes']} {x.get('por_anio')}")
    print({k: v["pasa"] for k, v in rep["decision"].items()}, "usar=", rep["usar"])
    return rep


if __name__ == "__main__":
    main()
