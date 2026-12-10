"""Velas OHLCV con volumen agresor (taker buy) -> permite CVD exacto por vela, en vivo y en histórico.

Convención Binance: en aggTrade, m=True significa que el comprador fue maker => el agresor VENDIÓ.
En klines, el campo 9 ("taker buy base asset volume") es el volumen comprador agresivo.
delta = compras agresivas − ventas agresivas = 2·bv − v.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np


@dataclass(slots=True)
class Bar:
    t: int        # apertura (ms UTC)
    o: float
    h: float
    l: float
    c: float
    v: float      # volumen base total
    bv: float     # volumen base comprado agresivamente
    n: int = 0    # número de operaciones

    @property
    def delta(self) -> float:
        return 2.0 * self.bv - self.v

    def as_dict(self) -> dict:
        return {"t": self.t, "o": self.o, "h": self.h, "l": self.l, "c": self.c, "v": self.v, "bv": self.bv, "n": self.n}


class BarSeries:
    """Serie de velas de una temporalidad, alimentada por operaciones o por velas históricas."""

    def __init__(self, tf_ms: int, maxlen: int = 1500):
        self.tf = tf_ms
        self.bars: deque[Bar] = deque(maxlen=maxlen)

    def add_trade(self, ts: int, price: float, qty: float, buyer_is_maker: bool) -> bool:
        """Agrega una operación. Devuelve True si abrió una vela nueva."""
        t0 = ts - ts % self.tf
        buy = 0.0 if buyer_is_maker else qty
        last = self.bars[-1] if self.bars else None
        if last is not None and t0 == last.t:
            last.h = max(last.h, price)
            last.l = min(last.l, price)
            last.c = price
            last.v += qty
            last.bv += buy
            last.n += 1
            return False
        if last is not None and t0 < last.t:
            return False  # operación fuera de orden (rara); se ignora para no reescribir velas cerradas
        if last is not None:
            # Rellenar huecos sin operaciones con velas planas (precio de cierre anterior)
            gap_t = last.t + self.tf
            while gap_t < t0:
                self.bars.append(Bar(gap_t, last.c, last.c, last.c, last.c, 0.0, 0.0, 0))
                gap_t += self.tf
        self.bars.append(Bar(t0, price, price, price, price, qty, buy, 1))
        return True

    def merge_bar(self, b: Bar) -> None:
        """Inserta/reemplaza una vela completa (backfill desde klines)."""
        if self.bars and b.t < self.bars[-1].t:
            return
        if self.bars and b.t == self.bars[-1].t:
            self.bars[-1] = b
        else:
            self.bars.append(b)

    def repair(self, bars: list[Bar]) -> int:
        """Sustituye velas pasadas por klines oficiales (p. ej. las velas planas que rellenan un corte). Devuelve cuántas."""
        by_t = {b.t: b for b in bars}
        n = 0
        for i, old in enumerate(self.bars):
            nb = by_t.get(old.t)
            if nb is not None and (old.v != nb.v or old.h != nb.h or old.l != nb.l):
                self.bars[i] = nb
                n += 1
        return n

    def arrays(self, last: int | None = None) -> dict[str, np.ndarray]:
        bars = list(self.bars)[-last:] if last else list(self.bars)
        return bars_to_arrays(bars)


def bars_to_arrays(bars: list[Bar]) -> dict[str, np.ndarray]:
    n = len(bars)
    out = {k: np.empty(n, dtype=np.float64) for k in ("t", "o", "h", "l", "c", "v", "bv")}
    for i, b in enumerate(bars):
        out["t"][i] = b.t
        out["o"][i] = b.o
        out["h"][i] = b.h
        out["l"][i] = b.l
        out["c"][i] = b.c
        out["v"][i] = b.v
        out["bv"][i] = b.bv
    return out


def resample(bars: list[Bar], tf_ms: int) -> list[Bar]:
    """Agrupa velas finas en una temporalidad mayor (p. ej. 1s -> 30s)."""
    out: list[Bar] = []
    for b in bars:
        t0 = b.t - b.t % tf_ms
        if out and out[-1].t == t0:
            o = out[-1]
            o.h, o.l, o.c = max(o.h, b.h), min(o.l, b.l), b.c
            o.v += b.v
            o.bv += b.bv
            o.n += b.n
        else:
            out.append(Bar(t0, b.o, b.h, b.l, b.c, b.v, b.bv, b.n))
    return out


def kline_to_bar(k: list) -> Bar:
    """Fila de /api/v3/klines, /fapi/v1/klines o CSV de data.binance.vision."""
    t = int(k[0])
    if t > 10**14:  # data.binance.vision spot usa microsegundos desde 2025
        t //= 1000
    return Bar(t, float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5]), float(k[9]), int(k[8]))
