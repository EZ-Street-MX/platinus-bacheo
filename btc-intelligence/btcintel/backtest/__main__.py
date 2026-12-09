"""Backtest walk-forward con datos REALES de Binance (data.binance.vision).

Ejemplos:
  python -m btcintel.backtest --months 2026-05 2026-06 2026-07 2026-08 2026-09 2026-10 2026-11
  python -m btcintel.backtest --months 2026-10 2026-11 --horizons 5m 15m --write-calibration
  python -m btcintel.backtest --synthetic          # SOLO prueba de la tubería; resultados sin valor
  python -m btcintel.backtest --months 2026-06 2026-07 2026-08 2026-09 2026-10 2026-11 --asistente   # + regla completa
  python -m btcintel.backtest --months ... --asistente --horizons     # solo el asistente (conserva los horizontes previos)
"""
from __future__ import annotations

import argparse
import json
import math
import random
import time
from pathlib import Path

from .. import prefs as pf
from ..bars import Bar
from ..config import ROOT, Settings
from . import assistant_bt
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
    ap.add_argument("--asistente", action="store_true", help="backtest de la regla completa del asistente (velas de 1 m)")
    ap.add_argument("--estilo", choices=list(pf.STYLES), default=pf.DEFAULT["estilo"], help="scalp | intradia | swing (larga)")
    ap.add_argument("--frecuencia", choices=list(pf.FREQS), default=pf.DEFAULT["frecuencia"])
    ap.add_argument("--barrer", action="store_true", help="con --asistente: las 9 combinaciones estilo x frecuencia")
    ap.add_argument("--workers", type=int, default=None, help="procesos para calcular señales (por defecto hasta 4)")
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
    if a.asistente:
        bars = synthetic(60_000) if a.synthetic else load_klines(a.symbol, "1m", a.months)
        print(f"[asistente] {len(bars)} velas de 1m; simulando la regla completa…", flush=True)
        keys = ("estilo", "frecuencia", "fuera_de_muestra", "comparacion", "resumen", "segundos_total")
        if a.barrer:
            combos = assistant_bt.sweep(bars, cfg, workers=a.workers, n_blocks=a.folds)
            report["asistente_combinaciones"] = combos
            rep = combos[f"{a.estilo}/{a.frecuencia}"]
            for k, r in combos.items():
                o, rs = r["fuera_de_muestra"], r["resumen"]
                print(f"[{k}] n={o.get('n', 0)} acierto={o.get('acierto_dir')} neto_medio_bps={o.get('neto_medio_bps')} "
                      f"neto_total_pct={o.get('neto_total_pct')} p_aleatorio={(r.get('comparacion') or {}).get('p_valor_vs_aleatorio')} "
                      f"duracion_min={rs.get('duracion_media_min')}", flush=True)
        else:
            rep = assistant_bt.run(bars, cfg, workers=a.workers, n_blocks=a.folds, estilo=a.estilo, frecuencia=a.frecuencia)
        report["asistente"] = rep   # la combinación elegida (la validación del asistente usa la del usuario)
        print(json.dumps({"asistente": {k: rep[k] for k in keys}}, ensure_ascii=False, indent=1))
        if not report["horizontes"]:   # solo asistente: conservar horizontes previos del mismo periodo y fuente
            try:
                old = json.loads(Path(a.out).read_text())
                if old.get("fuente") == report["fuente"] and old.get("periodo") == report["periodo"]:
                    report["horizontes"] = old.get("horizontes", {})
            except (OSError, ValueError):
                pass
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
