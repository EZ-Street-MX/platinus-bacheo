"""Backtest walk-forward con datos REALES de Binance (data.binance.vision).

Ejemplos:
  python -m btcintel.backtest --months 2026-05 2026-06 2026-07 2026-08 2026-09 2026-10 2026-11
  python -m btcintel.backtest --months 2026-10 2026-11 --horizons 5m 15m --write-calibration
  python -m btcintel.backtest --synthetic          # SOLO prueba de la tubería; resultados sin valor
"""
from __future__ import annotations

import argparse
import json
import math
import random
import time

from ..bars import Bar
from ..config import ROOT, Settings
from .data import load_klines
from .evaluate import calibration, scores_for, walk_forward

# horizonte -> (intervalo de velas, nº de velas del horizonte). Igual que el motor en vivo.
SETUP = {"5m": ("1m", 5), "15m": ("5m", 3), "1h": ("15m", 4)}


def synthetic(n: int, seed: int = 7) -> list[Bar]:
    r = random.Random(seed)
    px, out, t = 100_000.0, [], 1_700_000_000_000
    for i in range(n):
        o = px
        px *= math.exp(r.gauss(0, 0.001))
        v = abs(r.gauss(50, 15))
        out.append(Bar(t + i * 60_000, o, max(o, px) * 1.0003, min(o, px) * 0.9997, px, v, v * r.uniform(0.3, 0.7), 100))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--months", nargs="*", default=[])
    ap.add_argument("--horizons", nargs="*", default=list(SETUP))
    ap.add_argument("--folds", type=int, default=6)
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--write-calibration", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "data" / "backtest_report.json"))
    a = ap.parse_args()
    cfg = Settings()
    cost = 2 * (cfg.fee_bps + cfg.slippage_bps) / 1e4
    report = {"generado": int(time.time() * 1000), "fuente": "SINTÉTICO (sin valor)" if a.synthetic else "Binance USD-M klines (data.binance.vision)",
              "periodo": a.months, "costo_ida_y_vuelta_bps": cost * 1e4, "horizontes": {}}
    cal = {"direction_hit": {}, "meta": {"fuente": report["fuente"], "periodo": a.months, "generado": report["generado"]}}
    for hz in a.horizons:
        iv, h = SETUP[hz]
        bars = synthetic(20_000) if a.synthetic else load_klines(a.symbol, iv, a.months)
        print(f"[{hz}] {len(bars)} velas de {iv}; calculando puntajes…", flush=True)
        t0 = time.time()
        score, m = scores_for(bars)
        wf = walk_forward(score, m, h, cost, n_folds=a.folds)
        n0 = int(len(score) * 1 / (a.folds + 1))  # calibración solo con la parte que fue prueba
        wf["calibracion_oos"] = calibration(score, m, h, n0)
        wf["segundos"] = round(time.time() - t0, 1)
        report["horizontes"][hz] = wf
        cal["direction_hit"][hz] = wf["calibracion_oos"]
        print(json.dumps({hz: {"fuera_de_muestra": wf["fuera_de_muestra"], "comparacion": wf.get("comparacion")}}, ensure_ascii=False, indent=1))
    with open(a.out, "w") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    print("Reporte:", a.out)
    if a.write_calibration:
        if a.synthetic:
            print("No se escribe calibración con datos sintéticos.")
        else:
            cfg.calibration_path.write_text(json.dumps(cal, ensure_ascii=False, indent=1))
            print("Calibración:", cfg.calibration_path)


if __name__ == "__main__":
    main()
