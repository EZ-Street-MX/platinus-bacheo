"""Prueba confirmatoria pre-registrada de V4 (docs/research/confirmacion.md). Sin reoptimizar.
python -m btcintel.research.confirm [--symbols BTCUSDT ETHUSDT] -> data/confirm_report.json"""
from __future__ import annotations

import argparse
import json
import re
from dataclasses import replace
from pathlib import Path

import numpy as np

from ..config import ROOT
from .candidates import A_TendenciaRetroceso, D_SetupActual
from .harness import Market, metrics
from .variants import VARIANTES, run_v, p_one_sided, sim_v

TICKS = {"BTCUSDT": 0.1, "ETHUSDT": 0.01}   # tick de Binance USD-M
HOLDOUT_END = "2025-12"                     # BTC: solo meses < este (2025-12..2026-11 se usaron para elegir V4)
ALPHA = 0.05 / 4
V4 = next(v for v in VARIANTES if v.nombre.startswith("V4_"))


def available_months(symbol: str, directory: Path | None = None) -> list[str]:
    d = directory or ROOT / "data" / "hist" / "klines" / "1m"
    return sorted(m.group(1) for f in d.glob(f"{symbol}-1m-*.zip") if (m := re.search(r"-(\d{4}-\d{2})\.zip$", f.name)))


def max_dd_r(r: list[float]) -> float:
    if not r:
        return 0.0
    cum = np.concatenate(([0.0], np.cumsum(r)))
    return float(np.max(np.maximum.accumulate(cum) - cum))


def perm_p(m: Market, trades: list[dict], v, n_perm: int = 20000, seed: int = 0) -> float | None:
    """p = P(R medio con dirección aleatoria >= R medio real). El espejo que no llena aporta 0 R."""
    if len(trades) < 2:
        return None
    ra, rf = [], []
    for x in trades:
        ra.append(x["net_r"])
        alt = sim_v(m, x["t"], -x["d"], x["entry"], x["sp"], x["atr"], v)
        rf.append(0.0 if alt is None or alt["unfilled"] else alt["net_r"])
    ra, rf = np.array(ra), np.array(rf)
    pick = np.random.default_rng(seed).random((n_perm, len(ra))) < 0.5
    means = np.where(pick, ra, rf).mean(axis=1)
    return float((np.sum(means >= ra.mean()) + 1) / (n_perm + 1))


def summarize(m: Market, trades: list[dict], unfilled: int, v, span_days: float, n_perm: int = 20000) -> dict:
    r = [x["net_r"] for x in trades]
    g = metrics(trades, max(1.0, span_days))
    years = {}
    for y in sorted({int(np.datetime_as_string(np.datetime64(x["t"], "ms"), unit="Y")) for x in trades}):
        ry = [x["net_r"] for x in trades if int(np.datetime_as_string(np.datetime64(x["t"], "ms"), unit="Y")) == y]
        years[y] = {"n": len(ry), "exp_r": round(float(np.mean(ry)), 4), "max_dd_r": round(max_dd_r(ry), 2)}
    big = [y for y in years.values() if y["n"] >= 10]
    pos = sum(1 for y in big if y["exp_r"] > 0)
    p_t, p_pm = p_one_sided(r), perm_p(m, trades, v, n_perm)
    ok = bool(p_t is not None and p_pm is not None and p_t < ALPHA and p_pm < ALPHA and g.get("exp_r_neta", 0) > 0
              and big and pos > len(big) / 2)
    return {"n": len(trades), "sin_fill": unfilled, "exp_r_neta": g.get("exp_r_neta"), "t_stat": g.get("t_stat"), "p_t": p_t,
            "p_permutacion": p_pm, "max_dd_r": round(max_dd_r(r), 2), "por_anio": years, "anios_pos": f"{pos}/{len(big)}",
            "pasa": ok}


def confirm(symbol: str, cands: list, months: list[str], n_perm: int = 20000) -> dict:
    from ..backtest.data import load_klines
    bars = load_klines(symbol, "1m", months)
    m = Market(bars)
    span = (bars[-1].t - bars[0].t) / 86_400_000 - 30
    out = {"symbol": symbol, "meses": [months[0], months[-1], len(months)], "candidatos": {}}
    for mk in cands:
        c = mk(m)
        res = {}
        for nombre, v in (("realista_tick", replace(V4, tick=TICKS[symbol])), ("toque_cota_superior", V4)):
            tr, unf = run_v(m, c, v)
            res[nombre] = summarize(m, tr, unf, v, span, n_perm)
        out["candidatos"][c.nombre] = res
    return out


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(prog="btcintel.research.confirm")
    ap.add_argument("--symbols", nargs="*", default=["BTCUSDT", "ETHUSDT"])
    ap.add_argument("--perm", type=int, default=20000)
    ap.add_argument("--out", default=str(ROOT / "data" / "confirm_report.json"))
    a = ap.parse_args(argv)
    rep = {"alpha": ALPHA, "config": V4.nombre, "resultados": []}
    for s in a.symbols:
        ms = available_months(s)
        if s == "BTCUSDT":
            ms = [x for x in ms if x < HOLDOUT_END]
        if len(ms) < 3:
            print(s, "meses insuficientes:", len(ms))
            continue
        r = confirm(s, [A_TendenciaRetroceso, D_SetupActual], ms, a.perm)
        rep["resultados"].append(r)
        for cn, cv in r["candidatos"].items():
            for k, g in cv.items():
                print(f"{s} {cn[:1]} {k}: n={g['n']} sin_fill={g['sin_fill']} expR={g['exp_r_neta']} t={g['t_stat']} "
                      f"p_t={g['p_t'] and round(g['p_t'], 4)} p_perm={g['p_permutacion'] and round(g['p_permutacion'], 4)} "
                      f"DD={g['max_dd_r']} años+={g['anios_pos']} pasa={g['pasa']}")
                print("   ", {y: (v["n"], v["exp_r"]) for y, v in g["por_anio"].items()})
    p = Path(a.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rep, indent=1, ensure_ascii=False))
    return rep


if __name__ == "__main__":
    main()
