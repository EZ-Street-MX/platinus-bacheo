"""Simulador SINTÉTICO de mercado para demostrar y probar la aplicación sin conexión a Binance.

⚠ Sus datos NO son reales: la interfaz muestra un aviso permanente, se guardan en `sim.sqlite` y nunca deben usarse
para validar señales. Genera un paseo aleatorio con regímenes (calma/tendencia/ráfaga), libro con muros que aparecen
y se retiran, operaciones grandes y liquidaciones en las ráfagas.
"""
from __future__ import annotations

import asyncio
import math
import random
import time

from ..bars import Bar
from ..engine import Engine


class SimFeed:
    def __init__(self, engine: Engine, seed: int | None = None, start_price: float = 100_000.0):
        self.e = engine
        self.rng = random.Random(seed)
        self.px = start_price
        self.drift = 0.0
        self.vol = 0.00004
        self.u = 1
        self.oi = 80_000.0
        self.walls: dict[float, float] = {}

    def _backfill(self) -> None:
        """Historia sintética previa para que todos los horizontes tengan datos al arrancar."""
        now = int(time.time() * 1000)
        r = self.rng
        for tf, n in ((60_000, 1500), (300_000, 1500), (900_000, 1500), (3_600_000, 1000), (14_400_000, 1000), (86_400_000, 500), (5_000, 300), (15_000, 300)):
            px = self.px
            bars = []
            t0 = now - now % tf - n * tf
            path = []
            for _ in range(n):
                path.append(px)
                px *= math.exp(r.gauss(0, 0.0012 * math.sqrt(tf / 60_000)))
            scale = self.px / px   # que la serie termine en el precio actual
            for k, p in enumerate(path):
                o = p * scale
                c = (path[k + 1] if k + 1 < n else px) * scale
                hi = max(o, c) * (1 + abs(r.gauss(0, 0.0004)))
                lo = min(o, c) * (1 - abs(r.gauss(0, 0.0004)))
                v = abs(r.gauss(50, 15)) * tf / 60_000
                bv = v * min(0.95, max(0.05, 0.5 + (c - o) / o * 200 + r.gauss(0, 0.05)))
                bars.append(Bar(t0 + k * tf, o, hi, lo, c, v, bv, 100))
            self.e.backfill(tf, bars)
        for k in range(288):
            self.e.on_oi(now - (288 - k) * 300_000, self.oi * (1 + r.gauss(0, 0.002)))

    def _book_snapshot(self) -> dict:
        bids, asks = [], []
        for k in range(1, 400):
            bids.append([str(round(self.px - k * 1.0 - 0.1, 1)), str(round(abs(self.rng.gauss(0.4, 0.3)) + 0.01, 3))])
            asks.append([str(round(self.px + k * 1.0 + 0.1, 1)), str(round(abs(self.rng.gauss(0.4, 0.3)) + 0.01, 3))])
        return {"lastUpdateId": self.u, "bids": bids, "asks": asks}

    def _book_update(self, ts: int) -> dict:
        r = self.rng
        b, a = [], []
        # mantener niveles alrededor del precio
        for k in range(1, 40):
            b.append([str(round(self.px - k - 0.1, 1)), str(round(abs(r.gauss(0.4, 0.35)) + 0.01, 3))])
            a.append([str(round(self.px + k + 0.1, 1)), str(round(abs(r.gauss(0.4, 0.35)) + 0.01, 3))])
        # borrar niveles cruzados por el precio
        book = self.e.book
        for p in [p for p in book.bids if p >= self.px]:
            b.append([str(p), "0"])
        for p in [p for p in book.asks if p <= self.px]:
            a.append([str(p), "0"])
        # retirar niveles lejanos (Binance real los borra con q=0; sin esto el libro simulado crece sin límite)
        for p in [p for p in book.bids if p < self.px - 450]:
            b.append([str(p), "0"])
        for p in [p for p in book.asks if p > self.px + 450]:
            a.append([str(p), "0"])
        # muros: aparecen y a veces se retiran sin ser tocados (patrón tipo spoofing)
        if r.random() < 0.01:
            side = r.choice((-1, 1))
            p = round(self.px + side * r.uniform(20, 150)) + 0.1 * side
            self.walls[p] = r.uniform(15, 60)
        for p in list(self.walls):
            if r.random() < 0.02:
                (b if p < self.px else a).append([str(p), "0"])
                del self.walls[p]
            else:
                (b if p < self.px else a).append([str(p), str(round(self.walls[p], 3))])
        U, u = self.u, self.u + 1          # mismas reglas de continuidad que Binance USD-M (pu == u anterior)
        self.u = u
        return {"e": "depthUpdate", "E": ts, "U": U, "u": u, "pu": U, "b": b, "a": a}

    async def run(self) -> None:
        self._backfill()
        for name in ("sim_mercado", "sim_libro", "sim_oi"):
            st = self.e.feed(name)
            st.connected = True
        self.e.book.load_snapshot(self._book_snapshot())
        self.u = self.e.book.last_u
        r = self.rng
        regime_left = 0
        last_book = last_oi = 0
        while True:
            now = int(time.time() * 1000)
            if regime_left <= 0:
                kind = r.choices(("calma", "tendencia", "rafaga"), (0.6, 0.3, 0.1))[0]
                self.drift = 0.0 if kind == "calma" else r.choice((-1, 1)) * (0.000004 if kind == "tendencia" else 0.00002)
                self.vol = {"calma": 0.00003, "tendencia": 0.00005, "rafaga": 0.00008}[kind]
                regime_left = r.randint(100, 1200) if kind != "rafaga" else r.randint(30, 120)
                self.kind = kind
            regime_left -= 1
            n = r.randint(1, 6) if self.kind != "rafaga" else r.randint(4, 15)
            for _ in range(n):
                ret = self.drift + r.gauss(0, self.vol)
                self.px *= math.exp(ret)
                sell = r.random() < (0.5 - self.drift * 2500 if self.drift else 0.5)
                qty = round(r.expovariate(1 / 0.08), 4) + 0.001
                if r.random() < 0.004:
                    qty *= r.uniform(30, 120)
                self.e.on_trade(now, round(self.px, 1), qty, sell, "sim")
            if self.kind == "rafaga" and r.random() < 0.3:
                side = "SELL" if self.drift < 0 else "BUY"
                self.e.on_liquidation(now, side, self.px, r.uniform(1, 25), "sim")
            for st in ("sim_mercado",):
                self.e.feed(st).last_ms = now
                self.e.feed(st).msgs += n
            if now - last_book >= 100:
                self.e.book.apply(self._book_update(now))
                self.e.feed("sim_libro").last_ms = now
                self.e.feed("sim_libro").msgs += 1
                last_book = now
            if now - last_oi >= 10_000:
                self.oi *= 1 + r.gauss(self.drift * 20, 0.0008)
                self.e.on_oi(now, self.oi)
                self.e.on_mark(now, self.px, self.px * 0.9999, 0.0001 + r.gauss(0, 0.00005), now + 3_600_000)
                self.e.feed("sim_oi").last_ms = now
                last_oi = now
            await asyncio.sleep(0.05)


class SimAccount:
    """Cuenta DEMO (sintética) para probar la interfaz sin Binance: una posición larga ficticia con stop y objetivo."""
    configured = True

    def __init__(self, engine: Engine):
        self.e = engine
        self.entry = None

    async def run(self) -> None:
        return

    def public(self) -> dict:
        px = self.e.price
        if px != px:
            return {"status": "verificando", "configured": True, "demo": True}
        self.entry = self.entry or round(px * 0.998, 1)
        amt, lev = 0.01, 10
        liq = round(self.entry * (1 - 1 / lev) / (1 - 0.004), 1)
        pnl = (px - self.entry) * amt
        return {"status": "ok", "demo": True, "configured": True, "msg": "CUENTA DEMO (sintética)",
                "updated_ms": int(time.time() * 1000), "wallet": 500.0, "available": 400.0, "unrealized": round(pnl, 2),
                "margin_balance": round(500 + pnl, 2), "ip_restricted": True,
                "positions": [{"symbol": "BTCUSDT", "amt": amt, "entry": self.entry, "mark": px, "pnl": round(pnl, 2),
                               "liq": liq, "notional": round(amt * px, 2), "leverage": lev, "margin_type": "isolated",
                               "margin": round(amt * self.entry / lev, 2)}],
                "open_orders": [{"type": "STOP_MARKET", "side": "SELL", "price": 0.0, "stopPrice": round(self.entry * 0.99, 1),
                                 "qty": 0.0, "reduceOnly": True, "closePosition": True},
                                {"type": "TAKE_PROFIT_MARKET", "side": "SELL", "price": 0.0,
                                 "stopPrice": round(self.entry * 1.02, 1), "qty": 0.0, "reduceOnly": True,
                                 "closePosition": True}], "trades": [{"t": int(time.time() * 1000) - 600_000, "side": "BUY", "price": self.entry,
                                               "qty": amt, "pnl": 0.0, "fee": 0.04, "fee_asset": "USDT"}],
                "income": [{"t": int(time.time() * 1000) - 600_000, "type": "COMMISSION", "amount": -0.04, "asset": "USDT",
                            "symbol": "BTCUSDT"}]}
