"""python -m btcintel.research --months 2026-05 2026-06 ... | --synthetic [--days N]  ->  data/research_report.json"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from ..config import ROOT
from .candidates import all_candidates
from .harness import COST, Market, metrics, permutation_test, run_candidate, synthetic_1m, walk_forward

GRID = [(r, h) for r in (1.5, 2.0, 3.0) for h in (24, 72)]


def run(bars1m, real: bool, n_perm: int = 2000, seed: int = 0, cost: float = COST, cands: list[str] | None = None) -> dict:
    m = Market(bars1m)
    span = (bars1m[-1].t - bars1m[0].t) / 86_400_000
    out = {"datos_reales": bool(real), "aviso": ("Datos REALES de Binance USD-M 1m." if real else
           "SINTÉTICO (paseo aleatorio): solo valida la mecánica; ningún resultado vale como evidencia."),
           "dias": round(span, 1), "costo_por_lado": cost, "t": int(time.time()), "candidatos": {}}
    cs = [c for c in all_candidates(m) if not cands or c.nombre[0] in cands]
    nc = len(cs)
    for c in cs:
        tr = run_candidate(m, c, rr=2.0, horizon_h=48, cost=cost)
        g = metrics(tr, max(1.0, span - 30))
        perm = permutation_test(m, tr, 48, cost, n_perm, seed)
        wf = walk_forward(m, c, GRID if c.nombre[0] != "D" else [(None, 48)] + GRID, cost)
        sig = bool(perm.get("p_azar") is not None and perm["p_azar"] < 0.05 / nc and g.get("exp_r_neta", 0) > 0)
        out["candidatos"][c.nombre] = {"metricas_rr2_48h": g, "azar": perm, "walk_forward": wf,
                                       "significativo_bonferroni": sig, "alpha_bonferroni": round(0.05 / nc, 4)}
    return out


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(prog="btcintel.research")
    ap.add_argument("--months", nargs="*", default=[], help="YYYY-MM de klines 1m USD-M (data.binance.vision)")
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--days", type=int, default=120, help="días sintéticos")
    ap.add_argument("--perm", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--only", default="", help="letras de candidatos, p. ej. AB")
    ap.add_argument("--out", default=str(ROOT / "data" / "research_report.json"))
    a = ap.parse_args(argv)
    if a.synthetic:
        bars, real = synthetic_1m(a.days, a.seed + 3), False
    elif a.months:
        from ..backtest.data import load_klines
        bars, real = load_klines(a.symbol, "1m", a.months), True
    else:
        ap.error("indica --months o --synthetic")
    rep = run(bars, real, a.perm, a.seed, cands=list(a.only) or None)
    p = Path(a.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rep, indent=1, ensure_ascii=False))
    for k, v in rep["candidatos"].items():
        g = v["metricas_rr2_48h"]
        print(f"{k}: n={g.get('n')} tr/sem={g.get('trades_semana')} expR={g.get('exp_r_neta')} p_azar={v['azar'].get('p_azar')} "
              f"WF_expR={v['walk_forward']['oos'].get('exp_r_neta')} sig={v['significativo_bonferroni']}")
    print(rep["aviso"], "->", p)
    return rep
