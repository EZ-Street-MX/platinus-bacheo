"""Libro de órdenes local sincronizado con el protocolo de Binance (snapshot REST + diffs WebSocket)
y rastreador de liquidez (muros, aparición/retiro, patrones compatibles con spoofing).

Sincronización (documentación oficial de Binance):
  spot:    descartar eventos con u <= lastUpdateId; el primero debe cumplir U <= lastUpdateId+1 <= u;
           después cada evento debe tener U == u_anterior + 1.
  futuros: descartar u < lastUpdateId; el primero U <= lastUpdateId <= u; después pu == u_anterior.
Si la continuidad se rompe, se marca `synced=False` y el alimentador vuelve a pedir snapshot.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


BIN_FRAC = 0.0005   # 0.05 % del precio por bin
N_BINS = 40         # ±2 %


class BinnedBook:
    """Libro agregado (grabado por Engine._record) con la misma interfaz mínima que OrderBook para `market.book_evidence`.
    Permite que `learn --from-db` calcule el desequilibrio EXACTAMENTE como el motor en vivo."""
    synced = True

    def __init__(self, mid: float, bids: list[float], asks: list[float], bin_frac: float = BIN_FRAC):
        self._mid, self.b, self.a, self.f = mid, bids, asks, bin_frac

    def mid(self) -> float:
        return self._mid

    def imbalance(self, band_pct: float) -> float:
        n = int(round(band_pct / self.f))
        b, a = float(sum(self.b[:n])), float(sum(self.a[:n]))
        return (b - a) / (b + a) if b + a > 0 else 0.0


class OrderBook:
    def __init__(self, market: str = "futures"):
        self.market = market
        self.bids: dict[float, float] = {}
        self.asks: dict[float, float] = {}
        self.last_u: int | None = None
        self.synced = False
        self.last_event_ms = 0
        self.resyncs = 0

    def load_snapshot(self, snap: dict) -> None:
        self.bids = {float(p): float(q) for p, q in snap["bids"] if float(q) > 0}
        self.asks = {float(p): float(q) for p, q in snap["asks"] if float(q) > 0}
        self.last_u = int(snap["lastUpdateId"])
        self.synced = False  # pendiente del primer evento válido

    def apply(self, ev: dict) -> bool:
        """Aplica un evento depthUpdate. Devuelve False si se perdió la sincronía (requiere snapshot)."""
        if self.last_u is None:
            return False
        U, u = int(ev["U"]), int(ev["u"])
        if not self.synced:
            if self.market == "futures":
                if u < self.last_u:
                    return True
                if not (U <= self.last_u <= u):
                    return False
            else:
                if u <= self.last_u:
                    return True
                if not (U <= self.last_u + 1 <= u):
                    return False
            self.synced = True
        else:
            if self.market == "futures":
                if int(ev.get("pu", -1)) != self.last_u:
                    self.synced = False
                    return False
            elif U != self.last_u + 1:
                self.synced = False
                return False
        for p, q in ev["b"]:
            fp, fq = float(p), float(q)
            if fq == 0:
                self.bids.pop(fp, None)
            else:
                self.bids[fp] = fq
        for p, q in ev["a"]:
            fp, fq = float(p), float(q)
            if fq == 0:
                self.asks.pop(fp, None)
            else:
                self.asks[fp] = fq
        self.last_u = u
        self.last_event_ms = int(ev.get("E", 0))
        return True

    # --- consultas ---
    def best(self) -> tuple[float, float]:
        if not self.bids or not self.asks:
            return float("nan"), float("nan")
        return max(self.bids), min(self.asks)

    def mid(self) -> float:
        b, a = self.best()
        return (b + a) / 2

    def side_arrays(self, band_pct: float = 0.02) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """(precios_bid desc, qty_bid, precios_ask asc, qty_ask) dentro de ±band_pct del mid."""
        m = self.mid()
        if m != m:
            e = np.empty(0)
            return e, e, e, e
        lo, hi = m * (1 - band_pct), m * (1 + band_pct)
        bp = np.array(sorted((p for p in self.bids if p >= lo), reverse=True))
        ap = np.array(sorted(p for p in self.asks if p <= hi))
        bq = np.array([self.bids[p] for p in bp]) if len(bp) else np.empty(0)
        aq = np.array([self.asks[p] for p in ap]) if len(ap) else np.empty(0)
        return bp, bq, ap, aq

    def imbalance(self, band_pct: float) -> float:
        """(B − A)/(B + A) del volumen en reposo dentro de ±band_pct. −1..1."""
        bp, bq, ap, aq = self.side_arrays(band_pct)
        b, a = float(bq.sum()), float(aq.sum())
        return (b - a) / (b + a) if b + a > 0 else 0.0

    def binned(self, center: float, step: float, nbins: int) -> tuple[list[float], list[float]]:
        """Volumen por intervalos de precio alrededor de `center` (para el mapa de liquidez).
        Devuelve (bids_por_bin, asks_por_bin) con bin 0 = precio más bajo."""
        lo = center - step * nbins / 2
        bids = [0.0] * nbins
        asks = [0.0] * nbins
        for p, q in self.bids.items():
            k = int((p - lo) // step)
            if 0 <= k < nbins:
                bids[k] += q
        for p, q in self.asks.items():
            k = int((p - lo) // step)
            if 0 <= k < nbins:
                asks[k] += q
        return bids, asks

    def bins(self, mid: float | None = None, bin_frac: float = BIN_FRAC, n: int = N_BINS) -> tuple[float, list[float], list[float]]:
        """Libro agregado por distancia al mid: bin k = distancia relativa en [k, k+1)·bin_frac. (mid, bids, asks) en cantidad base.
        Es lo que `BinnedBook.imbalance` reutiliza: coincide con `imbalance()` en bandas múltiplos de bin_frac."""
        m = self.mid() if mid is None else mid
        bids, asks = [0.0] * n, [0.0] * n
        if m != m:
            return m, bids, asks
        step = m * bin_frac
        for p, q in self.bids.items():
            k = int((m - p) // step)
            if 0 <= k < n:
                bids[k] += q
        for p, q in self.asks.items():
            k = int((p - m) // step)
            if 0 <= k < n:
                asks[k] += q
        return m, [round(x, 6) for x in bids], [round(x, 6) for x in asks]

    def top(self, n: int) -> tuple[list[list[float]], list[list[float]]]:
        b = sorted(self.bids.items(), reverse=True)[:n]
        a = sorted(self.asks.items())[:n]
        return [[p, q] for p, q in b], [[p, q] for p, q in a]


@dataclass
class Wall:
    side: str        # "bid" | "ask"
    price: float
    qty: float
    first_ms: int
    last_ms: int
    peak_qty: float


class LiquidityTracker:
    """Detecta muros (niveles anormalmente grandes) y sigue su vida.

    Un muro que desaparece SIN que el precio llegue a él, poco después de aparecer, es un patrón
    *compatible* con spoofing. No prueba manipulación: también ocurre por cancelaciones legítimas.
    """

    def __init__(self, k: float = 8.0, min_usd: float = 1_000_000, band_pct: float = 0.01):
        self.k, self.min_usd, self.band = k, min_usd, band_pct
        self.walls: dict[tuple[str, float], Wall] = {}
        self.events: list[dict] = []   # aparición/retiro recientes (las consume el motor)

    def update(self, book: OrderBook, now_ms: int, last_trade_px: float) -> list[Wall]:
        bp, bq, ap, aq = book.side_arrays(self.band)
        if len(bq) < 5 or len(aq) < 5:
            return list(self.walls.values())
        med = float(np.median(np.concatenate((bq, aq))))
        mid = book.mid()
        seen = set()
        for side, ps, qs in (("bid", bp, bq), ("ask", ap, aq)):
            for p, q in zip(ps, qs):
                if q >= self.k * med and p * q >= self.min_usd:
                    key = (side, float(p))
                    seen.add(key)
                    w = self.walls.get(key)
                    if w is None:
                        self.walls[key] = Wall(side, float(p), float(q), now_ms, now_ms, float(q))
                        self.events.append({"t": now_ms, "type": "aparece", "side": side, "price": float(p),
                                            "usd": float(p * q)})
                    else:
                        w.qty, w.last_ms, w.peak_qty = float(q), now_ms, max(w.peak_qty, float(q))
        for key in list(self.walls):
            if key in seen:
                continue
            w = self.walls.pop(key)
            traded = (w.side == "bid" and last_trade_px <= w.price) or (w.side == "ask" and last_trade_px >= w.price)
            life = (now_ms - w.first_ms) / 1000
            dist = abs(w.price - mid) / mid * 100
            self.events.append({"t": now_ms, "type": "consumido" if traded else "retirado", "side": w.side,
                                "price": w.price, "usd": w.price * w.peak_qty, "life_s": round(life, 1),
                                "dist_pct": round(dist, 3),
                                "spoof_like": (not traded) and life < 30 and dist < 0.3})
        self.events = self.events[-200:]
        return list(self.walls.values())
