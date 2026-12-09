"""Ventaja de CADA detector de `features.bar_evidence` condicionada al régimen (`btcintel.regime`), fuera de muestra.

Uso:
  python -m btcintel.backtest.regime_bt --months 2026-06 2026-07 2026-08 2026-09 2026-10 2026-11 [--horizons 5m 15m]
  python -m btcintel.backtest.regime_bt --synthetic       # SOLO prueba de la tubería (efecto plantado); sin valor

Método (anti-sesgo, coherente con evaluate.py):
1. Por detector: operaciones NO solapadas en cada vela donde dispara con dirección (evaluate.select/trade): entrada en la
   apertura de i+1, salida al cierre de i+h. Cada operación se etiqueta con el régimen de la vela i (causal).
   `compresion_volatilidad` (dirección 0) no es evaluable direccionalmente: multiplicador 1.0.
2. Estadístico por (detector, régimen r): t de Welch de la diferencia de retorno direccional BRUTO medio dentro de r
   frente a fuera de r (bruto: el costo es igual en todos los regímenes y no cambia la diferencia; el neto con costos se
   reporta con evaluate.stats y la comparación contra dirección aleatoria con evaluate.baselines).
3. Walk-forward (mismos bloques que evaluate.walk_forward): en cada bloque se mira SOLO el entrenamiento previo; si
   |t| > 2 se "propone" el signo. Fuera de muestra = unión de los bloques de prueba.
4. Significancia fuera de muestra: permutación por DESPLAZAMIENTO CIRCULAR de la serie de regímenes dentro del tramo
   fuera de muestra (conserva la persistencia de los regímenes y el agrupamiento de volatilidad; rompe solo la
   alineación régimen–retorno). p bilateral, corregido por Holm sobre todas las celdas evaluadas.
5. Celda significativa ⇔ p_Holm < alpha, n dentro y fuera >= min_n_oos, y al menos un bloque de entrenamiento propuso el
   mismo signo y ninguno mayoritariamente el contrario (acuerdo >= 0.5).
6. Multiplicador (discreto y conservador) solo para celdas significativas; el resto 1.0:
   diferencia > 0 y ventaja en r > 0 => 1.5;  diferencia < 0 y ventaja en r <= 0 => 0.0;  diferencia < 0 y ventaja > 0 => 0.5.
7. `usar` = datos_reales AND alguna celda significativa. Con --synthetic, datos_reales=false => usar=false siempre.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import time
from pathlib import Path

import numpy as np

from ..bars import Bar, bars_to_arrays
from ..features import bar_evidence, compute
from ..regime import DEFAULTS as REGIME_DEFAULTS, REGIMES, classify_series
from .evaluate import Trades, baselines, select, stats, trade

DETECTORS = ("flujo_agresivo", "volumen_anormal", "absorcion", "divergencia_cvd", "compresion_volatilidad",
             "ruptura", "trampa", "tendencia", "rsi_extremo")
SETUP = {"5m": ("1m", 5), "15m": ("5m", 3), "1h": ("15m", 4)}   # igual que backtest/__main__.py
WARM = 400


def detector_signals(a: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Serie d·s por detector (suma si dispara varias veces en la misma vela). Causal: bar_evidence(f, i) lee <= i."""
    f = compute(a)
    N = len(a["c"])
    sig = {k: np.zeros(N) for k in DETECTORS}
    for i in range(N):
        for e in bar_evidence(f, i):
            if e.key not in sig:
                sig[e.key] = np.zeros(N)
            sig[e.key][i] += e.direction * e.strength
    return sig


def _welch(x_in: np.ndarray, x_out: np.ndarray) -> float:
    n1, n2 = len(x_in), len(x_out)
    if n1 < 2 or n2 < 2:
        return float("nan")
    se = math.sqrt(np.var(x_in, ddof=1) / n1 + np.var(x_out, ddof=1) / n2)
    return float((np.mean(x_in) - np.mean(x_out)) / se) if se > 0 else float("nan")


def _welch_perm(x: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """t de Welch vectorizado: mask (P×T bool) = dentro del régimen. Devuelve P valores (NaN si n < 2)."""
    m = mask.astype(float)
    n1 = m.sum(1)
    n2 = len(x) - n1
    s1, q1 = m @ x, m @ (x * x)
    S, Q = x.sum(), (x * x).sum()
    s2, q2 = S - s1, Q - q1
    with np.errstate(invalid="ignore", divide="ignore"):
        mu1, mu2 = s1 / n1, s2 / n2
        v1 = (q1 - n1 * mu1 ** 2) / (n1 - 1)
        v2 = (q2 - n2 * mu2 ** 2) / (n2 - 1)
        t = (mu1 - mu2) / np.sqrt(v1 / n1 + v2 / n2)
    t[(n1 < 2) | (n2 < 2)] = np.nan
    return t


def _holm(p: dict) -> dict:
    keys = sorted(p, key=lambda k: p[k])
    m, out, run = len(keys), {}, 0.0
    for r, k in enumerate(keys):
        run = max(run, min(1.0, (m - r) * p[k]))
        out[k] = run
    return out


def _multiplier(diff_t: float, edge_r: float) -> float:
    if diff_t > 0:
        return 1.5 if edge_r > 0 else 1.0
    return 0.0 if edge_r <= 0 else 0.5


def evaluate_regimes(a: dict[str, np.ndarray], h: int, cost: float, n_folds: int = 6, n_perm: int = 2000,
                     alpha: float = 0.05, min_n_train: int = 20, min_n_oos: int = 30, datos_reales: bool = False,
                     regime_params: dict | None = None, seed: int = 12345, sig: dict | None = None) -> dict:
    N = len(a["c"])
    reg = classify_series(a, regime_params)["code"]
    sig = sig if sig is not None else detector_signals(a)
    f_sd = compute(a).ret_sd
    m = {"c": a["c"], "o": a["o"], "t": a["t"], "sd": f_sd}
    edges = np.linspace(WARM, N, n_folds + 2).astype(int)
    oos_lo = int(edges[1])
    L = N - oos_lo
    rng = np.random.default_rng(seed)
    shifts = rng.integers(max(1, int(0.1 * L)), max(2, int(0.9 * L)), n_perm) if L > 10 else np.array([], int)
    reg_oos = reg[oos_lo:]
    detail: dict = {}
    pvals: dict = {}
    pending: dict = {}
    for key, s in sig.items():
        idx, d = select(s, 1e-12, h, WARM, N)
        if key == "compresion_volatilidad" or len(idx) == 0:
            detail[key] = {"nota": "sin dirección (contexto) o sin disparos: no evaluable", "n": int(len(idx))}
            continue
        tr = trade(idx, d, m, h, cost)
        lab = reg[idx]
        g = tr.gross
        # --- walk-forward: propuesta de signo usando solo entrenamiento previo a cada bloque
        props = {r: [] for r in range(len(REGIMES))}
        for k in range(1, len(edges) - 1):
            msk = (idx < edges[k]) & (lab >= 0)
            for r in range(len(REGIMES)):
                xin, xout = g[msk & (lab == r)], g[msk & (lab != r)]
                if len(xin) >= min_n_train and len(xout) >= min_n_train:
                    t = _welch(xin, xout)
                    props[r].append(int(np.sign(t)) if abs(t) > 2 else 0)
                else:
                    props[r].append(None)
        # --- fuera de muestra
        oo = (idx >= oos_lo) & (lab >= 0)
        I, D, G, LB = idx[oo], d[oo], g[oo], lab[oo]
        tro = trade(I, D, m, h, cost)
        detail[key] = {"oos_total": stats(tro, m, h), "regimenes": {}}
        perm_lab = reg_oos[(I[None, :] - oos_lo + shifts[:, None]) % L] if len(shifts) and len(I) else None
        for r, name in enumerate(REGIMES):
            inr = LB == r
            xin, xout = G[inr], G[~inr]
            cell = {"n_dentro": int(inr.sum()), "n_fuera": int((~inr).sum()),
                    "propuestas_entreno": props[r]}
            sub = Trades(I[inr], D[inr], tro.net[inr], tro.gross[inr])
            cell["oos"] = stats(sub, m, h)
            if len(sub.idx):
                cell["comparacion"] = baselines(sub, m, h, cost)
            if len(xin) >= min_n_oos and len(xout) >= min_n_oos and perm_lab is not None:
                t_obs = _welch(xin, xout)
                tp = _welch_perm(G, perm_lab == r)
                tp = tp[~np.isnan(tp)]
                if t_obs == t_obs and len(tp):
                    p = (1 + int(np.sum(np.abs(tp) >= abs(t_obs)))) / (1 + len(tp))
                    cell.update({"t_welch_oos": round(t_obs, 3), "p_perm": round(p, 5),
                                 "ventaja_dentro_bps": round(float(np.mean(xin)) * 1e4, 3),
                                 "ventaja_fuera_bps": round(float(np.mean(xout)) * 1e4, 3)})
                    pvals[(key, name)] = p
                    pending[(key, name)] = (t_obs, float(np.mean(xin)), props[r])
            detail[key]["regimenes"][name] = cell
    holm = _holm(pvals) if pvals else {}
    mult = {k: {r: 1.0 for r in REGIMES} for k in sig}
    sig_cells = []
    for (key, name), padj in holm.items():
        t_obs, edge_r, pr = pending[(key, name)]
        votes = [x for x in pr if x]
        agree = (sum(1 for x in votes if x == np.sign(t_obs)) / len(votes)) if votes else 0.0
        ok = padj < alpha and len(votes) > 0 and agree >= 0.5
        cell = detail[key]["regimenes"][name]
        cell.update({"p_holm": round(padj, 5), "acuerdo_entreno": round(agree, 3), "significativo": bool(ok)})
        if ok:
            mult[key][name] = _multiplier(t_obs, edge_r)
            sig_cells.append({"detector": key, "regimen": name, "multiplicador": mult[key][name],
                              "t_welch_oos": round(t_obs, 3), "p_holm": round(padj, 5)})
    reg_valid = reg[oos_lo:][reg[oos_lo:] >= 0]
    return {
        "h_velas": h, "costo_ida_y_vuelta_bps": round(cost * 1e4, 3), "n_velas": N, "bloques": n_folds,
        "inicio_oos": int(a["t"][oos_lo]) if oos_lo < N else None, "alpha": alpha, "permutaciones": int(len(shifts)),
        "distribucion_regimen_oos": {nm: round(float(np.mean(reg_valid == r)), 4) if len(reg_valid) else None
                                     for r, nm in enumerate(REGIMES)},
        "celdas_evaluadas": len(pvals), "significativas": sig_cells,
        "datos_reales": bool(datos_reales), "usar": bool(datos_reales and sig_cells), "multiplicadores": mult, "detalle": detail,
    }


def synthetic_regimes(n: int, seed: int = 3, planted: bool = True, k_eff: float = 6.0) -> list[Bar]:
    """Serie con tramos tendenciales (deriva) y laterales (reversión a la media) y dos niveles de volatilidad.
    planted=True: el flujo agresivo neto de las últimas 10 velas predice el retorno siguiente con signo + en tendencia y
    − en lateral (efecto DEPENDIENTE DEL RÉGIMEN). planted=False y sin tramos => paseo aleatorio puro."""
    r = random.Random(seed)
    px, out, fr, i = 100_000.0, [], [], 0
    while i < n:
        L = r.randint(300, 700)
        trend = r.random() < 0.5 if planted else False
        sd = 0.0007 if r.random() < 0.5 else 0.0016
        mu = (1 if r.random() < 0.5 else -1) * 0.5 * sd
        level = math.log(px)
        for _ in range(min(L, n - i)):
            o = px
            fmean = (sum(fr) / len(fr) - 0.5) if fr else 0.0
            if not planted:
                drift = 0.0
            elif trend:
                drift = mu + k_eff * sd * fmean
            else:
                drift = -0.1 * (math.log(px) - level) - k_eff * sd * fmean
            px *= math.exp(r.gauss(drift, sd if planted else 0.001))
            v = abs(r.gauss(50, 10)) + 1
            frac = r.uniform(0.3, 0.7)
            out.append(Bar(1_700_000_000_000 + i * 60_000, o, max(o, px) * 1.0002, min(o, px) * 0.9998, px, v, v * frac, 10))
            fr = (fr + [frac])[-10:]
            i += 1
    return out


def main() -> None:
    from ..config import ROOT, Settings
    from .data import load_klines
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--months", nargs="*", default=[])
    ap.add_argument("--horizons", nargs="*", default=["5m"])
    ap.add_argument("--folds", type=int, default=6)
    ap.add_argument("--perm", type=int, default=2000)
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "data" / "regime_weights.json"))
    a = ap.parse_args()
    if not a.synthetic and not a.months:
        ap.error("indica --months (datos reales) o --synthetic")
    cfg = Settings()
    cost = 2 * (cfg.fee_bps + cfg.slippage_bps) / 1e4
    real = not a.synthetic
    rep = {"version": 1, "generado": int(time.time() * 1000), "datos_reales": real,
           "fuente": "Binance USD-M klines (data.binance.vision)" if real else "SINTÉTICO con efecto plantado (sin valor)",
           "symbol": a.symbol, "periodo": a.months, "params_regimen": dict(REGIME_DEFAULTS), "regimenes": list(REGIMES),
           "horizontes": {}}
    for hz in a.horizons:
        iv, h = SETUP[hz]
        bars = synthetic_regimes(30_000) if a.synthetic else load_klines(a.symbol, iv, a.months)
        print(f"[{hz}] {len(bars)} velas de {iv}; detectores + régimen…", flush=True)
        t0 = time.time()
        blk = evaluate_regimes(bars_to_arrays(bars), h, cost, n_folds=a.folds, n_perm=a.perm, alpha=a.alpha,
                               datos_reales=real)
        blk["intervalo"] = iv
        blk["segundos"] = round(time.time() - t0, 1)
        rep["horizontes"][hz] = blk
        print(json.dumps({hz: {k: blk[k] for k in ("celdas_evaluadas", "significativas", "usar",
                                                    "distribucion_regimen_oos")}}, ensure_ascii=False, indent=1))
    rep["usar"] = bool(real and any(b["usar"] for b in rep["horizontes"].values()))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1))
    print("Pesos por régimen:", a.out, "| usar =", rep["usar"])


if __name__ == "__main__":
    main()
