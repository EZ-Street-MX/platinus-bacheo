"""Footprint (volumen por precio y lado agresor) construido con CADA aggTrade; perfil de volumen (POC/VAH/VAL).

Se guarda a resolución de 1 minuto y celdas de CELL USD, solo celdas con volumen (comprimido). Las temporalidades
5m/15m/1h se agregan al vuelo desde esas velas de 1 m. Comprador agresivo = buyer_is_maker False (convención Binance).
Solo existe desde que la app recibe operaciones (o desde el relleno REST de aggTrades): `desde_ms` lo dice.
El precio de cada celda es su LÍMITE INFERIOR: celda k de tamaño s cubre [k·s, (k+1)·s).
"""
from __future__ import annotations

import math

CELL = 5.0
KEEP_MS = 24 * 3_600_000
MIN_MS = 60_000
TF_STEP = {"1m": 5.0, "5m": 10.0, "15m": 25.0, "1h": 50.0}   # tamaño de celda en USD por temporalidad
TF_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000}


def norm_step(step: float) -> float:
    """Múltiplo de CELL (≥ CELL) para poder agregar sin repartir celdas."""
    return max(CELL, round(float(step) / CELL) * CELL)


def nice_step(x: float) -> float:
    """Redondea a 1/2/5 × 10^k."""
    if not (x > 0) or not math.isfinite(x):
        return CELL
    e = 10 ** math.floor(math.log10(x))
    for m in (1, 2, 5, 10):
        if x <= m * e:
            return m * e
    return 10 * e


class FpBar:
    __slots__ = ("t", "o", "h", "l", "c", "ft", "lt", "cells")

    def __init__(self, t: int, ts: int, price: float):
        self.t, self.o, self.h, self.l, self.c, self.ft, self.lt = t, price, price, price, price, ts, ts
        self.cells: dict[int, list[float]] = {}


def _levels(cells: dict[int, list[float]], step: float) -> dict[int, list[float]]:
    """Reagrupa celdas de CELL a `step` (múltiplo de CELL)."""
    if step == CELL:
        return cells
    out: dict[int, list[float]] = {}
    for k, (b, s) in cells.items():
        j = math.floor(k * CELL / step + 1e-9)
        o = out.get(j)
        if o is None:
            out[j] = [b, s]
        else:
            o[0] += b
            o[1] += s
    return out


def stats(levels: list[list[float]]) -> tuple[float | None, float, float]:
    """(poc, delta, volumen) de [[precio, buy, sell]]."""
    if not levels:
        return None, 0.0, 0.0
    poc = max(levels, key=lambda x: x[1] + x[2])[0]
    b = sum(x[1] for x in levels)
    s = sum(x[2] for x in levels)
    return poc, b - s, b + s


def value_area(levels: list[list[float]], step: float, pct: float = 0.70) -> dict:
    """POC y área de valor (método estándar: se añaden de a dos niveles, el lado con más volumen, hasta `pct`).
    levels: [[precio, buy, sell]] con precio = límite inferior de celda."""
    if not levels:
        return {"poc": None, "vah": None, "val": None}
    lv = sorted(levels, key=lambda x: x[0])
    lo = round(lv[0][0] / step)
    n = round(lv[-1][0] / step) - lo + 1
    vol = [0.0] * n
    for p, b, s in lv:
        vol[round(p / step) - lo] += b + s
    total = sum(vol)
    ip = max(range(n), key=lambda i: vol[i])
    a = z = ip
    acc = vol[ip]
    while acc < pct * total and (a > 0 or z < n - 1):
        up = (vol[z + 1] if z + 1 < n else 0.0) + (vol[z + 2] if z + 2 < n else 0.0)
        dn = (vol[a - 1] if a - 1 >= 0 else 0.0) + (vol[a - 2] if a - 2 >= 0 else 0.0)
        if z + 1 >= n or (a > 0 and dn > up):
            for _ in range(2):
                if a > 0 and acc < pct * total:
                    a -= 1
                    acc += vol[a]
        else:
            for _ in range(2):
                if z < n - 1 and acc < pct * total:
                    z += 1
                    acc += vol[z]
    return {"poc": (lo + ip) * step, "vah": (lo + z) * step, "val": (lo + a) * step}


class Footprint:
    def __init__(self) -> None:
        self.bars: dict[int, FpBar] = {}
        self.version = 0
        self.first_ms: int | None = None
        self.live_start: int | None = None     # primera operación en vivo
        self.hist_until = 0                    # último ts del relleno REST (las operaciones en vivo <= esto se ignoran)

    def add(self, ts: int, price: float, qty: float, buyer_is_maker: bool, hist: bool = False) -> None:
        if hist:
            if self.live_start is not None and ts >= self.live_start:
                return
            self.hist_until = max(self.hist_until, ts)
        else:
            if self.live_start is None:
                self.live_start = ts
            if ts <= self.hist_until:
                return
        t0 = ts - ts % MIN_MS
        b = self.bars.get(t0)
        if b is None:
            b = self.bars[t0] = FpBar(t0, ts, price)
            if len(self.bars) > KEEP_MS // MIN_MS + 30:
                cut = max(self.bars) - KEEP_MS
                for k in [k for k in self.bars if k < cut]:
                    del self.bars[k]
        else:
            if price > b.h:
                b.h = price
            if price < b.l:
                b.l = price
            if ts < b.ft:
                b.ft, b.o = ts, price
            if ts >= b.lt:
                b.lt, b.c = ts, price
        k = int(price // CELL)
        c = b.cells.get(k)
        if c is None:
            c = b.cells[k] = [0.0, 0.0]
        c[1 if buyer_is_maker else 0] += qty
        self.version += 1
        if self.first_ms is None or ts < self.first_ms:
            self.first_ms = ts

    # ---------- consulta ----------
    def _merge(self, mins: list[FpBar], step: float, t0: int) -> dict:
        cells = {}
        for m in mins:
            for k, (b, s) in _levels(m.cells, step).items():
                o = cells.get(k)
                if o is None:
                    cells[k] = [b, s]
                else:
                    o[0] += b
                    o[1] += s
        levels = [[round(k * step, 4), round(b, 6), round(s, 6)] for k, (b, s) in sorted(cells.items())]
        poc, delta, vol = stats(levels)
        return {"t": t0, "o": mins[0].o, "h": max(m.h for m in mins), "l": min(m.l for m in mins), "c": mins[-1].c,
                "v": round(vol, 6), "delta": round(delta, 6), "poc": poc, "levels": levels}

    def _groups(self, tf_ms: int) -> dict[int, list[FpBar]]:
        g: dict[int, list[FpBar]] = {}
        for t in sorted(self.bars):
            g.setdefault(t - t % tf_ms, []).append(self.bars[t])
        return g

    def bars_tf(self, tf: str, limit: int) -> list[dict]:
        ms, step = TF_MS[tf], TF_STEP[tf]
        g = self._groups(ms)
        return [self._merge(g[t], step, t) for t in sorted(g)[-limit:]]

    def open_bar(self, tf: str) -> dict | None:
        """Vela abierta (la más reciente) de la temporalidad."""
        if not self.bars:
            return None
        ms = TF_MS[tf]
        t0 = max(self.bars)
        t0 -= t0 % ms
        mins = [self.bars[t] for t in sorted(self.bars) if t0 <= t < t0 + ms]
        return self._merge(mins, TF_STEP[tf], t0) if mins else None

    def covers(self, from_ms: int) -> bool:
        return self.first_ms is not None and self.first_ms <= from_ms + MIN_MS

    def range_levels(self, from_ms: int, to_ms: int, step: float) -> list[list[float]]:
        step = norm_step(step)
        mins = [b for t, b in self.bars.items() if from_ms - from_ms % MIN_MS <= t < to_ms]
        if not mins:
            return []
        m = self._merge(sorted(mins, key=lambda b: b.t), step, 0)
        return m["levels"]
