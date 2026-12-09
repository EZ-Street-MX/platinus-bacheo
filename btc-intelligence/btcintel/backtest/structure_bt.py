"""¿Filtrar las entradas por acuerdo de estructura multi-temporalidad mejora la regla actual, fuera de muestra y neto de costos?

Uso:
  python -m btcintel.backtest.structure_bt --months 2026-06 2026-07 2026-08 [--synthetic]

Método (anti-sesgo, coherente con evaluate.py):
1. Base: velas de 5m y la regla actual (evaluate.scores_for). Temporalidades 5m/15m/1h/4h agregadas desde esas velas.
2. Tendencia de estructura por temporalidad (structure.scan): causal; en una vela base solo se usa la última vela de la
   temporalidad YA CERRADA (alineada por marca de tiempo).
3. Filtro (sin parámetros ajustados): se conserva la señal solo si sign(puntaje) == sign(acuerdo) y |acuerdo| >= 0.5,
   con acuerdo = media de las tendencias (±1/0) de las 4 temporalidades.
4. Ambas variantes pasan por evaluate.walk_forward (umbral elegido con datos previos); se compara el neto medio fuera de
   muestra y contra dirección aleatoria (baselines).
5. Significancia: permutación por desplazamiento circular de la serie de acuerdo (rompe la alineación con el precio,
   conserva su persistencia); p = (1+#{neto_perm >= neto_obs})/(1+P).
6. usar = datos_reales AND p < alpha AND neto_filtrado > neto_base AND neto_filtrado > 0. Sintético => usar=false.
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
from ..structure import TFS, scan
from .evaluate import scores_for, walk_forward

STEP_MS = 5 * 60_000
K = {"5m": 1, "15m": 3, "1h": 12, "4h": 48}
MIN_ACUERDO = 0.5


def trend_by_tf(a: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Tendencia (±1/0) de cada temporalidad alineada a cada vela base 5m, usando solo velas ya cerradas."""
    t = a["t"].astype(np.int64)
    out = {}
    for tf in TFS:
        k = K[tf]
        if k == 1:
            out[tf] = scan(a)["trend"].astype(float)
            continue
        gid = t // (k * STEP_MS)
        ug, first = np.unique(gid, return_index=True)
        last = np.append(first[1:], len(t)) - 1
        cols = {"o": [], "h": [], "l": [], "c": []}
        for j in range(len(ug)):
            sl = slice(first[j], last[j] + 1)
            cols["o"].append(a["o"][sl][0]); cols["h"].append(a["h"][sl].max())
            cols["l"].append(a["l"][sl].min()); cols["c"].append(a["c"][sl][-1])
        ga = {x: np.array(v) for x, v in cols.items()}
        gtr = scan(ga)["trend"]
        pos = np.searchsorted(ug, gid)
        complete = ((t + STEP_MS) % (k * STEP_MS)) == 0          # esta vela base cierra su grupo
        pos = np.where(complete, pos, pos - 1)
        out[tf] = np.where(pos >= 0, gtr[np.maximum(pos, 0)], 0).astype(float)
    return out


def agreement(a: dict[str, np.ndarray]) -> np.ndarray:
    return np.mean([v for v in trend_by_tf(a).values()], axis=0)


def filtered_score(score: np.ndarray, ac: np.ndarray) -> np.ndarray:
    keep = (np.sign(score) == np.sign(ac)) & (np.abs(ac) >= MIN_ACUERDO)
    return np.where(keep, score, 0.0)


def evaluate_structure(a: dict[str, np.ndarray], h: int, cost: float, n_folds: int = 6, n_perm: int = 100,
                       alpha: float = 0.05, datos_reales: bool = True, seed: int = 7) -> dict:
    bars = [Bar(int(a["t"][i]), a["o"][i], a["h"][i], a["l"][i], a["c"][i], a["v"][i], a["bv"][i]) for i in range(len(a["c"]))]
    sc, m = scores_for(bars)
    ac = agreement(a)
    base = walk_forward(sc, m, h, cost, n_folds)
    filt = walk_forward(filtered_score(sc, ac), m, h, cost, n_folds)
    mu = lambda r: r["fuera_de_muestra"].get("neto_medio_bps") if r["fuera_de_muestra"].get("n") else None
    mb, mf = mu(base), mu(filt)
    p = None
    if mf is not None:
        rng = random.Random(seed)
        ge = 0
        for _ in range(n_perm):
            sh = rng.randrange(max(1, len(ac) // 10), len(ac) - max(1, len(ac) // 10))
            r = mu(walk_forward(filtered_score(sc, np.roll(ac, sh)), m, h, cost, n_folds))
            ge += 1 if (r is not None and r >= mf) else 0
        p = (1 + ge) / (1 + n_perm)
    usar = bool(datos_reales and p is not None and p < alpha and mb is not None and mf > mb and mf > 0)
    return {"base": base["fuera_de_muestra"], "filtrado": filt["fuera_de_muestra"],
            "comparacion_filtrado": filt.get("comparacion", {}), "neto_base_bps": mb, "neto_filtrado_bps": mf,
            "p_permutacion": p, "n_perm": n_perm, "alpha": alpha, "usar": usar,
            "fraccion_acuerdo_alto": round(float(np.mean(np.abs(ac) >= MIN_ACUERDO)), 4)}


def synthetic(n: int = 20_000, seed: int = 5) -> list[Bar]:
    """Paseo aleatorio SIN ventaja (la tubería no debe encontrar nada). Sin valor como evidencia."""
    r = random.Random(seed)
    px, out = 100_000.0, []
    for i in range(n):
        o = px
        px *= math.exp(r.gauss(0.0, 0.002))
        v = abs(r.gauss(50, 10)) + 1
        out.append(Bar(1_700_000_000_000 + i * STEP_MS, o, max(o, px) * 1.0003, min(o, px) * 0.9997, px, v, v * r.uniform(0.3, 0.7), 10))
    return out


def main() -> None:
    from ..config import ROOT, Settings
    from .data import load_klines
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--months", nargs="*", default=[])
    ap.add_argument("--horizon", type=int, default=3, help="velas de 5m (3 = 15m)")
    ap.add_argument("--folds", type=int, default=6)
    ap.add_argument("--perm", type=int, default=100)
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "data" / "structure_weights.json"))
    x = ap.parse_args()
    if not x.synthetic and not x.months:
        ap.error("indica --months (datos reales) o --synthetic")
    cfg = Settings()
    cost = 2 * (cfg.fee_bps + cfg.slippage_bps) / 1e4
    real = not x.synthetic
    bars = synthetic() if x.synthetic else load_klines(x.symbol, "5m", x.months)
    print(f"{len(bars)} velas de 5m; estructura 5m/15m/1h/4h…", flush=True)
    t0 = time.time()
    res = evaluate_structure(bars_to_arrays(bars), x.horizon, cost, x.folds, x.perm, x.alpha, real)
    rep = {"version": 1, "generado": int(time.time() * 1000), "datos_reales": real,
           "fuente": "Binance USD-M klines 5m (data.binance.vision)" if real else "SINTÉTICO paseo aleatorio (sin valor)",
           "symbol": x.symbol, "periodo": x.months, "horizonte_velas_5m": x.horizon,
           "costo_ida_y_vuelta_bps": cost * 1e4, "segundos": round(time.time() - t0, 1), **res}
    Path(x.out).parent.mkdir(parents=True, exist_ok=True)
    Path(x.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1))
    print(json.dumps({k: rep[k] for k in ("neto_base_bps", "neto_filtrado_bps", "p_permutacion", "usar")}))
    print("Pesos de estructura:", x.out, "| usar =", rep["usar"])


if __name__ == "__main__":
    main()
