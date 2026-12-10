"""¿Cuántas veces por hora cambia el piso/techo mostrado? Antes (por tick / cada minuto) vs después (cierre 5m + histéresis).

Simula el motor sobre velas 1m reales (caché data/hist/levels_bt_<SIM>.npz). Ticks emulados: 4 por minuto (apertura,
extremo 1, extremo 2, cierre; orden alcista o-l-h-c, bajista o-h-l-c), así que "antes" es una COTA INFERIOR del parpadeo
real por segundo. Sin liquidaciones/absorción históricas (el motor en vivo las suma como bonos). Resultados en
docs/research/niveles_v2.md (sección Estabilidad).
Uso: python3 -m btcintel.research.levels_estabilidad [--days 14] [--end 2026-12-01] [--symbol BTCUSDT]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone

import numpy as np

from .. import levels as L
from .. import micro_levels as M
from .levels_bt import load_arrays

MIN = 60_000


def _ticks(o, h, l, c):
    return (o, l, h, c) if c >= o else (o, h, l, c)


def _old_name(k: dict, px: float) -> str:
    """web/app.js nkInfo/nkName ANTES del cambio: tipo por posición del precio en vivo; 'roto' si quedó del lado contrario."""
    tipo = "resistencia" if k["precio"] > px else "soporte"
    cruz = (k["tipo"] == "soporte" and px < k["precio"]) or (k["tipo"] == "resistencia" and px > k["precio"])
    return ("Piso roto" if k["tipo"] == "soporte" else "Techo roto") if cruz else ("Piso" if tipo == "soporte" else "Techo")


def _new_name(k: dict) -> str:
    """web/app.js DESPUÉS: rol y 'roto' del servidor (cambian solo al cierre 5m)."""
    if k.get("roto"):
        return "Piso roto" if k.get("tipo_orig") == "soporte" else "Techo roto"
    return "Piso" if k["tipo"] == "soporte" else "Techo"


def _pick_by_px(z: list, px: float):
    """web microShown: zona más cercana con centro <= px (piso) y > px (techo)."""
    def dist(x):
        return 0 if x["desde"] <= px <= x["hasta"] else (px - x["hasta"] if px > x["hasta"] else x["desde"] - px)
    lo = [x for x in z if (x["desde"] + x["hasta"]) / 2 <= px]
    hi = [x for x in z if (x["desde"] + x["hasta"]) / 2 > px]
    f = lambda s: (s and (lambda m: (m["desde"], m["hasta"]))(min(s, key=dist))) or None   # noqa: E731
    return f(lo), f(hi)


def _pick_by_tipo(z: list, px: float):
    """Propuesta para web: rol del servidor (estable) y el primero de cada lado: piso = soporte más alto, techo = resistencia más baja."""
    sop = [(x["desde"], x["hasta"]) for x in z if x["tipo"] == "soporte"]
    res = [(x["desde"], x["hasta"]) for x in z if x["tipo"] == "resistencia"]
    return (max(sop) if sop else None), (min(res) if res else None)


class _Count:
    def __init__(self, t0: int):
        self.t0, self.prev, self.ch = t0, None, []

    def see(self, t: int, v) -> None:
        if self.prev is not None and v != self.prev:
            self.ch.append(t)
        self.prev = v

    def stats(self, t1: int) -> dict:
        hours = max(1, (t1 - self.t0) // 3_600_000)
        per = np.bincount(((np.asarray(self.ch, dtype=np.int64) - self.t0) // 3_600_000).astype(int), minlength=hours)[:hours]
        return {"cambios_h_media": round(float(per.mean()), 2), "mediana": float(np.median(per)), "p90": float(np.percentile(per, 90)),
                "pct_horas_<=2": round(float((per <= 2).mean()) * 100, 1), "horas": int(hours)}


def run(symbol: str = "BTCUSDT", days: int = 14, end: str = "2026-12-01") -> dict:
    a = load_arrays(symbol)
    t_end = int(datetime.fromisoformat(end).replace(tzinfo=timezone.utc).timestamp() * 1000)
    t_beg = t_end - days * L.DAY_MS
    i0, i1 = int(np.searchsorted(a["t"], t_beg)), int(np.searchsorted(a["t"], t_end))
    names = ("nk_precio", "nk_etiqueta", "nk_total")
    old = {k: _Count(t_beg) for k in names + ("micro5_px", "micro1_px")}
    new = {k: _Count(t_beg) for k in names + ("micro5_px", "micro1_px", "micro5_tipo", "micro1_tipo", "micro5_lista", "micro1_lista", "micro5_piso", "micro5_techo")}
    trk, mtr = L.NivelClaveTracker(), M.MicroTracker()
    nk_old, z_old, lv_cache = None, {"1m": [], "5m": []}, {}
    for i in range(i0, i1):
        now = int(a["t"][i]) + MIN                         # la vela i acaba de cerrar
        w = {k: v[max(0, i + 1 - 52_000):i + 1] for k, v in a.items()}
        w15 = {k: v[-1500:] for k, v in w.items()}
        px = float(a["c"][i])
        if now % 300_000 == 0 or not lv_cache:
            lv_cache = L.key_levels(w, now)
        if now % 900_000 == 0 or nk_old is None:            # ANTES: recálculo cada 15m
            nk_old = L.nivel_clave(lv_cache["levels"], px, now, w)
        z_old["1m"] = M.compute_tf("1m", w15, now)          # ANTES: 1m cada minuto, 5m cada 5 min
        if now % 300_000 == 0 or not z_old["5m"]:
            z_old["5m"] = M.compute_tf("5m", w15, now)
        zn = mtr.update(w15, now)
        for j, p in enumerate(_ticks(a["o"][i + 1] if i + 1 < len(a["o"]) else px, a["h"][i + 1] if i + 1 < len(a["h"]) else px,
                                     a["l"][i + 1] if i + 1 < len(a["l"]) else px, a["c"][i + 1] if i + 1 < len(a["c"]) else px)):
            ts = now + j * 15_000                           # ticks dentro del minuto siguiente
            p = float(p)
            ko = (L.nivel_clave_tick(nk_old, p) or {}).get("nivel_clave")
            kn = (trk.update(lv_cache["levels"], p, ts, w) or {}).get("nivel_clave")
            vo = (ko["precio"], _old_name(ko, p)) if ko else None
            vn = (kn["precio"], _new_name(kn)) if kn else None
            for d, v in ((old, vo), (new, vn)):
                d["nk_precio"].see(ts, v and v[0]); d["nk_etiqueta"].see(ts, v and v[1]); d["nk_total"].see(ts, v)
            old["micro5_px"].see(ts, _pick_by_px(z_old["5m"], p)); old["micro1_px"].see(ts, _pick_by_px(z_old["1m"], p))
            new["micro5_px"].see(ts, _pick_by_px(zn["5m"], p)); new["micro1_px"].see(ts, _pick_by_px(zn["1m"], p))
            new["micro5_tipo"].see(ts, _pick_by_tipo(zn["5m"], p)); new["micro1_tipo"].see(ts, _pick_by_tipo(zn["1m"], p))
            pt = _pick_by_tipo(zn["5m"], p)
            new["micro5_piso"].see(ts, pt[0]); new["micro5_techo"].see(ts, pt[1])
            new["micro5_lista"].see(ts, [(x["desde"], x["hasta"]) for x in zn["5m"]]); new["micro1_lista"].see(ts, [(x["desde"], x["hasta"]) for x in zn["1m"]])
    return {"symbol": symbol, "desde": datetime.fromtimestamp(t_beg / 1000, timezone.utc).isoformat()[:10], "hasta": end,
            "antes": {k: v.stats(t_end) for k, v in old.items()}, "despues": {k: v.stats(t_end) for k, v in new.items()}}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--end", default="2026-12-01")
    ns = ap.parse_args(argv)
    print(json.dumps(run(ns.symbol, ns.days, ns.end), indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
