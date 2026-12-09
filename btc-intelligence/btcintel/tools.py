"""Vistas de las herramientas de análisis (footprint, perfil de volumen, OI, liquidaciones, mapa, grandes, MACD).
Funciones puras sobre un Engine; el servidor solo las expone. Real y estimado van siempre separados y marcados."""
from __future__ import annotations

import math

from . import footprint as fpm
from . import liqmap as lm
from .indicators import macd as macd_fn

OI_TF = {"5m": 300_000, "15m": 900_000, "1h": 3_600_000}
SUPUESTOS = ("ESTIMACIÓN, no dato medido: un aumento de open interest es posición nueva; su lado se infiere del delta agresor "
             "de las operaciones entre muestras (delta>0 largos, <0 cortos); entrada = VWAP; reparto por apalancamiento "
             "5x/10x/25x/50x/100x con pesos supuestos y margen aislado; se excluye lo ya cruzado por el precio y se resta "
             "lo liquidado realmente. No modela cierres ni margen cruzado.")


def liq_item(x: dict) -> dict:
    """Liquidación REAL. side = lado liquidado ('long' si la orden forzada fue SELL)."""
    return {"t": x["t"], "side": "long" if lm._liq_side(x["side"]) > 0 else "short", "price": x["price"],
            "qty": x["qty"], "usd": x["usd"], "venue": x["venue"], "real": True}


def big_item(sw: dict) -> dict:
    return {"t": sw["t"], "price": sw["price"], "qty": round(sw["qty"], 4), "usd": round(sw["usd"]),
            "side": "sell" if sw["sell"] else "buy"}


def footprint(e, tf: str, limit: int) -> dict:
    return {"tf": tf, "step": fpm.TF_STEP[tf], "bars": e.fp.bars_tf(tf, limit), "desde_ms": e.fp.first_ms}


def _candle_levels(e, from_ms: int, to_ms: int, step: float) -> list[list[float]]:
    cells: dict[int, list[float]] = {}
    for b in e.series[60_000].bars:
        if b.t < from_ms - from_ms % 60_000 or b.t >= to_ms or b.v <= 0:
            continue
        k0, k1 = math.floor(b.l / step), math.floor(b.h / step)
        n = k1 - k0 + 1
        for k in range(k0, k1 + 1):
            c = cells.setdefault(k, [0.0, 0.0])
            c[0] += b.bv / n
            c[1] += (b.v - b.bv) / n
    return [[round(k * step, 4), round(b, 6), round(s, 6)] for k, (b, s) in sorted(cells.items())]


def vprofile(e, from_ms: int, to_ms: int, step: float | None) -> dict:
    cov = e.fp.covers(from_ms)
    if step is None or not step > 0:
        lo = [b.l for b in e.series[60_000].bars if from_ms <= b.t < to_ms]
        hi = [b.h for b in e.series[60_000].bars if from_ms <= b.t < to_ms]
        step = fpm.nice_step((max(hi) - min(lo)) / 60) if lo else 10.0
    step = fpm.norm_step(step)
    levels = e.fp.range_levels(from_ms, to_ms, step) if cov else []
    fuente = "operaciones"
    if not levels:
        levels, fuente = _candle_levels(e, from_ms, to_ms, step), "velas"
    out = {"step": step, "levels": levels, **fpm.value_area(levels, step), "fuente": fuente, "from_ms": from_ms, "to_ms": to_ms}
    if fuente == "velas":
        out["aproximado"] = True
        out["nota"] = "Volumen de cada vela de 1 m repartido uniformemente entre su mínimo y máximo: aproximación."
    return out


def oi(e, tf: str, limit: int) -> dict:
    ms = OI_TF[tf]
    by: dict[int, float] = {}
    for t, v in sorted(e.oi_hist):
        by[t - t % ms] = v           # último valor de cada intervalo
    closes = {b.t: b.c for b in e.series[60_000].bars}
    pts = []
    for t in sorted(by)[-limit:]:
        px = closes.get(t - t % 60_000) or (e.price if e.price == e.price else None)
        pts.append([t, by[t], by[t] * px if px else None])
    return {"tf": tf, "points": pts}


def liquidations(e, hours: float) -> dict:
    cut = e.now() - int(hours * 3_600_000)
    out = {"real": [liq_item(x) for x in e.liq_real if x["t"] >= cut]}
    if e.cfg.mode == "sim":
        out["sintetico"] = True
    return out


def _bins(m: dict) -> list[list[float]]:
    return [[b["price"], round(b["long_usd"]), round(b["short_usd"])] for b in m.get("bins", [])]


def liqmap(e, hours: float) -> dict:
    now = e.now()
    m = e.liq_map
    if m is None and e.price == e.price:
        m = lm.estimate_map(list(e.oi), list(e.ctx_trades), list(e.liqs), price=e.price, now=now)
    cut = now - int(hours * 3_600_000)
    return {"estimado": True, "supuestos": SUPUESTOS,
            "actual": {"bins": _bins(m) if m else [], "bin_usd": (m or {}).get("bin_usd", 0.0)},
            "historial": [h for h in e.liq_hist if h["t"] >= cut]}


def rebin(m: dict, factor: int = 4, max_dist: float = 0.10) -> dict:
    """Mapa para el historial: bins más gruesos y solo ±max_dist del precio (memoria acotada)."""
    step = (m.get("bin_usd") or 0.0) * factor
    ref = m.get("price") or 0.0
    acc: dict[int, list[float]] = {}
    if step > 0:
        for b in m["bins"]:
            if abs(b["price"] / ref - 1) > max_dist:
                continue
            a = acc.setdefault(int(round(b["price"] / step)), [0.0, 0.0])
            a[0] += b["long_usd"]
            a[1] += b["short_usd"]
    return {"t": m["now"], "bin_usd": step,
            "bins": [[round(k * step, 2), round(v[0]), round(v[1])] for k, v in sorted(acc.items())]}


def bigtrades(e, hours: float) -> dict:
    cut = e.now() - int(hours * 3_600_000)
    return {"min_usd": round(e.big_threshold()), "items": [x for x in e.big_hist if x["t"] >= cut]}


def macd(e, tf: str, limit: int) -> dict:
    from .engine import CHART_TFS
    arr = e.series[CHART_TFS[tf]].arrays()
    if len(arr["c"]) == 0:
        return {"tf": tf, "points": []}
    line, sig, hist = macd_fn(arr["c"], 12, 26, 9)
    n = len(arr["c"])
    s = max(0, n - limit)
    return {"tf": tf, "points": [[int(arr["t"][i]), float(line[i]), float(sig[i]), float(hist[i])] for i in range(s, n)]}
