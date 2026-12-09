"""Delta REAL por minuto (aggTrades USD-M, scripts/descargar_aggtrades.py) alineado a las velas 1m del loader existente.

Compara contra la aproximación taker_buy de klines (delta = 2*bv - v). Solo lectura de data/hist/delta_1m/*.npz.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..backtest.data import CACHE, load_klines

DIR = CACHE / "delta_1m"


def load_delta(months: list[str], dir: Path = DIR) -> dict[str, np.ndarray]:
    """Concatena los meses 'YYYY-MM' disponibles. Devuelve arrays t, buy_vol, sell_vol, delta, n_trades, vwap."""
    parts = []
    for m in months:
        p = dir / f"{m}.npz"
        if not p.exists():
            raise FileNotFoundError(f"{p}: ejecuta scripts/descargar_aggtrades.py --meses {m}")
        with np.load(p) as z:
            parts.append({k: z[k] for k in z.files})
    return {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}


def align(bars, d: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Alinea el delta real a las velas (por t de apertura). Devuelve t, delta_real, delta_aprox, v_real, v_bar (solo minutos comunes)."""
    idx = {int(t): i for i, t in enumerate(d["t"])}
    sel = [(b, idx[b.t]) for b in bars if b.t in idx]
    ii = np.array([i for _, i in sel], dtype=int)
    return {"t": np.array([b.t for b, _ in sel], dtype=np.int64),
            "delta_real": d["delta"][ii], "delta_aprox": np.array([b.delta for b, _ in sel]),
            "v_real": d["buy_vol"][ii] + d["sell_vol"][ii], "v_bar": np.array([b.v for b, _ in sel])}


def comparar(a: dict[str, np.ndarray]) -> dict:
    """Correlación y error entre delta real y aproximación taker_buy (minutos con volumen)."""
    if len(a["t"]) < 3:
        return {"n": int(len(a["t"]))}
    r, x = a["delta_real"], a["delta_aprox"]
    corr = float(np.corrcoef(r, x)[0, 1])
    signo = float(np.mean(np.sign(r) == np.sign(x)))
    return {"n": int(len(r)), "corr_delta": corr, "acuerdo_signo": signo,
            "max_abs_dif": float(np.max(np.abs(r - x))),
            "dif_vol_rel_max": float(np.max(np.abs(a["v_real"] - a["v_bar"]) / np.maximum(a["v_bar"], 1e-9)))}


def reporte(months: list[str]) -> dict:
    return comparar(align(load_klines("BTCUSDT", "1m", months), load_delta(months)))


if __name__ == "__main__":
    import sys
    print(reporte(sys.argv[1:] or ["2026-11"]))
