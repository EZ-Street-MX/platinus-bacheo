"""Backtest walk-forward del sesgo direccional (btcintel/bias.py) con su histéresis y permanencia completas.

Uso:
  python -m btcintel.backtest.bias_bt                       # últimos 12 meses completos + 1 de calentamiento (reales)
  python -m btcintel.backtest.bias_bt --months 2025-11 ...  # meses explícitos (el primero se usa de calentamiento)
  python -m btcintel.backtest.bias_bt --synthetic           # SOLO mecánica; datos_reales=false

Método (sin parámetros ajustados: pesos/umbrales fijados a priori => todo el periodo evaluado es fuera de muestra):
1. Velas de 15 m USD-M BTCUSDT de data.binance.vision (load_klines). 1h se agrega desde 15 m; 4h/1d desde 1h (bias.py).
2. score_series sobre 1h (causal) y run_path en cada cierre de 15 m con la última vela 1h cerrada (igual que en vivo).
3. Métricas tras el calentamiento (30 días): % de tiempo por estado, cambios/semana, acierto ±1 % (evaluate_changes con
   velas de 15 m: misma vela toca ambos => "ambiguo"), retorno medio a 24 h por estado, retorno por paso de la posición
   (pos[j]·r[j+1] − costo·|Δpos|, costo 0.05 % por unidad de cambio).
4. Baselines: siempre long; momentum simple 7d (signo del retorno de 168 h, recalculado cada hora); dirección aleatoria
   con los mismos cambios = desplazamiento circular de la serie de estados (conserva nº y duración de cambios).
5. p = (1+#{media_perm >= media_obs})/(1+P). comprobado = datos_reales AND p<0.05 AND media > siempre_long AND
   media > momentum_7d. Sintético => comprobado=false siempre.
Salida: data/bias_report.json (reales) o data/bias_report_synthetic.json (--synthetic).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import time
from pathlib import Path

import numpy as np

from ..bars import Bar, bars_to_arrays, resample
from ..bias import DAY_MS, H_MS, M15_MS, PARAMS, bias_stats, evaluate_changes, run_path, score_series

ROOT = Path(__file__).resolve().parents[2]
COST = 0.0005
WARMUP_MS = 30 * DAY_MS
STEPS_24H = 96


def synthetic_15m(days: int = 400, seed: int = 11) -> list[Bar]:
    """Paseo con tramos de deriva (+/0/−) de 2-10 días y flujo agresor correlacionado. Solo para la mecánica."""
    rng = np.random.default_rng(seed)
    n = days * 96
    drift = np.zeros(n)
    i = 0
    while i < n:
        L = int(rng.integers(2 * 96, 10 * 96))
        drift[i:i + L] = rng.choice([1.5e-4, 0.0, -1.5e-4])
        i += L
    r = drift + rng.normal(0, 2e-3, n)
    c = 60_000 * np.exp(np.cumsum(r))
    o = np.concatenate(([60_000.0], c[:-1]))
    wick = np.abs(rng.normal(0, 1e-3, (2, n)))
    h = np.maximum(o, c) * (1 + wick[0])
    l = np.minimum(o, c) * (1 - wick[1])
    v = rng.uniform(500, 1500, n)
    bv = v * np.clip(0.5 + 40 * r + rng.normal(0, 0.03, n), 0.05, 0.95)
    t0 = 1_700_000_000_000 - 1_700_000_000_000 % DAY_MS
    return [Bar(int(t0 + k * M15_MS), float(o[k]), float(h[k]), float(l[k]), float(c[k]), float(v[k]), float(bv[k]))
            for k in range(n)]


def last_months(n: int, today: dt.date | None = None) -> list[str]:
    d = (today or dt.date.today()).replace(day=1)
    out = []
    for _ in range(n):
        d = (d - dt.timedelta(days=1)).replace(day=1)
        out.append(d.strftime("%Y-%m"))
    return out[::-1]


def _hold_stats(pos: np.ndarray, r_next: np.ndarray) -> np.ndarray:
    dpos = np.abs(np.diff(pos, prepend=0))
    return pos * r_next - COST * dpos


def _changes_from_pos(pos: np.ndarray, t: np.ndarray, px: np.ndarray) -> list[dict]:
    idx = np.nonzero(np.diff(pos, prepend=0))[0]
    return [{"t": int(t[i]), "dir": int(pos[i]), "price": float(px[i])} for i in idx]


def run(bars15: list[Bar], real: bool, n_perm: int = 1000, seed: int = 5) -> dict:
    a15 = bars_to_arrays(bars15)
    a1h = bars_to_arrays(resample([Bar(b.t, b.o, b.h, b.l, b.c, b.v, b.bv, b.n) for b in bars15], H_MS))
    t0 = time.time()
    s = score_series(a1h)
    step_t = a15["t"].astype(np.int64) + M15_MS                  # cierre de cada vela de 15 m
    px = a15["c"]
    dirs, changes = run_path(s, a1h["t"], step_t, px)
    start = step_t[0] + WARMUP_MS
    m = step_t >= start
    if m.sum() < 2 * STEPS_24H:
        raise ValueError("Muy pocos datos tras el calentamiento")
    n = len(px)
    r_next = np.zeros(n)
    r_next[:-1] = px[1:] / px[:-1] - 1
    f24 = np.full(n, np.nan)
    f24[:-STEPS_24H] = px[STEPS_24H:] / px[:-STEPS_24H] - 1
    pos = dirs.astype(float)
    sel = np.nonzero(m)[0][:-1]
    weeks = (step_t[sel[-1]] - step_t[sel[0]]) / (7 * DAY_MS)
    chg_eval = [c for c in changes if c["t"] >= start]
    ev = evaluate_changes(chg_eval, a15)

    def strat(p: np.ndarray, name: str) -> dict:
        rr = _hold_stats(p[sel], r_next[sel])
        n_chg = int(np.count_nonzero(np.diff(p[sel])))
        return {"nombre": name, "ret_medio_paso": float(rr.mean()), "ret_total_simple": float(rr.sum()),
                "cambios": n_chg, "cambios_semana": round(n_chg / weeks, 2)}

    # baselines
    c1h_idx = np.searchsorted(a1h["t"].astype(np.int64) + H_MS, step_t, side="right") - 1
    r168 = s["r168"]
    mom = np.where(c1h_idx >= 0, np.sign(np.nan_to_num(r168[np.maximum(c1h_idx, 0)])), 0.0)
    obs = strat(pos, "sesgo")
    base_long = strat(np.ones(n), "siempre_long")
    base_mom = strat(mom, "momentum_7d")
    rng = np.random.default_rng(seed)
    ps = pos[sel]
    rn = r_next[sel]
    L = len(ps)
    min_shift = min(7 * 96, L // 4)
    perm = []
    for _ in range(n_perm):
        k = int(rng.integers(min_shift, L - min_shift))
        q = np.roll(ps, k)
        perm.append(float((q * rn - COST * np.abs(np.diff(q, prepend=0))).mean()))
    perm = np.array(perm)
    p_val = float((1 + np.sum(perm >= obs["ret_medio_paso"])) / (1 + n_perm))
    # aleatorio con mismos cambios: acierto ±1 % (una permutación representativa por cada 50)
    perm_hits = []
    for _ in range(min(50, n_perm)):
        k = int(rng.integers(min_shift, L - min_shift))
        q = np.roll(ps, k)
        st = bias_stats(evaluate_changes(_changes_from_pos(q, step_t[sel], px[sel]), a15))
        perm_hits.append(st["24h"]["todos"]["tasa_acierto"])
    perm_hits = [x for x in perm_hits if x is not None]
    # estado y tiempo
    dsel = dirs[sel]
    tiempo = {lab: round(float(np.mean(dsel == k)), 4) for k, lab in ((1, "LONG"), (-1, "SHORT"), (0, "SIN VENTAJA"))}
    ret24 = {}
    for k, lab in ((1, "LONG"), (-1, "SHORT"), (0, "SIN VENTAJA")):
        x = f24[sel][(dsel == k) & ~np.isnan(f24[sel])]
        ret24[lab] = {"n_pasos": int(len(x)), "ret_medio_24h": round(float(x.mean()), 5) if len(x) else None}
    # estabilidad por trimestre (~91 días)
    qlen = 91 * 96
    trimestres = []
    for a in range(0, L, qlen):
        b = min(L, a + qlen)
        if b - a < 30 * 96:
            continue
        trimestres.append({"desde": int(step_t[sel][a]), "ret_medio_paso_sesgo": float(_hold_stats(ps[a:b], rn[a:b]).mean()),
                           "ret_medio_paso_long": float(rn[a:b].mean())})
    stats = bias_stats(ev)
    supera = obs["ret_medio_paso"] > base_long["ret_medio_paso"] and obs["ret_medio_paso"] > base_mom["ret_medio_paso"]
    return {
        "datos_reales": bool(real),
        "comprobado": bool(real and p_val < 0.05 and supera),
        "desde": int(step_t[sel[0]]), "hasta": int(step_t[sel[-1]]), "semanas": round(weeks, 1),
        "params": {k: (list(v) if isinstance(v, tuple) else v) for k, v in PARAMS.items()}, "costo_por_cambio": COST,
        "tiempo_por_estado": tiempo, "cambios": len(chg_eval), "cambios_semana": round(len(chg_eval) / weeks, 2),
        "acierto_1pct": stats, "ret_24h_por_estado": ret24,
        "estrategia": obs, "baselines": {"siempre_long": base_long, "momentum_7d": base_mom,
                                          "aleatorio_mismos_cambios": {
                                              "p_valor": round(p_val, 4), "permutaciones": n_perm,
                                              "ret_medio_paso_perm_media": float(perm.mean()),
                                              "tasa_acierto_24h_perm_media": round(float(np.mean(perm_hits)), 4) if perm_hits else None}},
        "supera_baselines": bool(supera), "trimestres": trimestres,
        "segundos": round(time.time() - t0, 1),
        "nota": "Pesos/umbrales a priori (sin ajuste). Acierto con velas de 15 m: 'ambiguo' si una vela toca ±1 % a la vez. "
                "Niveles y posicionamiento no entran al puntaje (sin historia suficiente para validarlos).",
    }


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--months", nargs="*", help="AAAA-MM; el primero sirve de calentamiento")
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--perm", type=int, default=1000)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    if a.synthetic:
        bars, real = synthetic_15m(), False
        out = Path(a.out) if a.out else ROOT / "data" / "bias_report_synthetic.json"
    else:
        from .data import load_klines                       # import diferido: requiere red / caché data/hist
        months = a.months or last_months(13)
        bars, real = load_klines(a.symbol, "15m", months), True
        out = Path(a.out) if a.out else ROOT / "data" / "bias_report.json"
    rep = run(bars, real, n_perm=a.perm)
    rep["generado"] = int(time.time() * 1000)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, ensure_ascii=False, indent=1))
    e = rep["estrategia"]
    print(f"datos_reales={rep['datos_reales']} comprobado={rep['comprobado']} cambios/sem={rep['cambios_semana']} "
          f"tiempo={rep['tiempo_por_estado']} p={rep['baselines']['aleatorio_mismos_cambios']['p_valor']} "
          f"ret/paso sesgo={e['ret_medio_paso']:.2e} long={rep['baselines']['siempre_long']['ret_medio_paso']:.2e} "
          f"mom7d={rep['baselines']['momentum_7d']['ret_medio_paso']:.2e} -> {out}")
    return rep


if __name__ == "__main__":
    main()
