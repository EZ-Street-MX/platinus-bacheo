"""Alimentadores reales: Binance USD-M (operaciones, liquidaciones, mark/funding, libro, OI) y Bybit (liquidaciones).

Solo endpoints PÚBLICOS: no se usa ninguna clave API. Reconexión automática con espera exponencial y vigilancia
de inactividad. URLs confirmadas contra LiquidityMapperFast (MIT), que las usa en producción (2026).
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import time

import httpx
import websockets

from ..bars import kline_to_bar, resample
from ..engine import Engine

log = logging.getLogger("btcintel.feeds")
STALE_S = 30  # sin mensajes en este tiempo => reconectar


async def _ws_loop(engine: Engine, name: str, url: str, on_msg, on_open=None, subscribe: dict | None = None,
                   app_ping: dict | None = None) -> None:
    st = engine.feed(name)
    delay = 1.0
    while True:
        try:
            async with websockets.connect(url, ping_interval=20, ping_timeout=20, max_size=2**23, open_timeout=15) as ws:
                st.connected, st.error, delay = True, "", 1.0
                if subscribe:
                    await ws.send(json.dumps(subscribe))
                if on_open:
                    await on_open()
                pinger = None
                if app_ping:  # pings de aplicación (Bybit los exige; su 'pong' mantiene viva la vigilancia)
                    async def _ping() -> None:
                        while True:
                            await asyncio.sleep(15)
                            await ws.send(json.dumps(app_ping))
                    pinger = asyncio.get_running_loop().create_task(_ping())
                try:
                    await _recv_loop(ws, st, on_msg)
                finally:
                    if pinger:
                        pinger.cancel()
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 — cualquier fallo de red => reconectar
            st.connected, st.error = False, f"{type(e).__name__}: {str(e)[:120]}"
            st.reconnects += 1
            log.warning("%s desconectado (%s); reintento en %.0fs", name, st.error, delay)
            await asyncio.sleep(delay + random.random())
            delay = min(delay * 2, 30.0)


async def _recv_loop(ws, st, on_msg) -> None:
    while True:
        raw = await asyncio.wait_for(ws.recv(), timeout=STALE_S)
        st.last_ms = int(time.time() * 1000)
        st.msgs += 1
        await on_msg(json.loads(raw))


class BinanceFeeds:
    def __init__(self, engine: Engine):
        self.e = engine
        self.cfg = engine.cfg
        self.sym = self.cfg.symbol.lower()
        self.http = httpx.AsyncClient(timeout=15)
        self.depth_buf: list[dict] = []
        self.resync_lock = asyncio.Lock()

    async def run(self) -> None:
        await self.backfill()
        tasks = [self.market_ws(), self.depth_ws(), self.oi_poller()]
        if self.cfg.use_bybit_liq:
            tasks.append(self.bybit_ws())
        await asyncio.gather(*tasks)

    # ---------- histórico inicial (REST) ----------
    async def backfill(self) -> None:
        st = self.e.feed("rest")
        base = self.cfg.fut_rest
        for iv, tf, lim in (("1m", 60_000, 1500), ("5m", 300_000, 1500), ("15m", 900_000, 1500), ("1h", 3_600_000, 1000)):
            try:
                r = await self.http.get(f"{base}/fapi/v1/klines", params={"symbol": self.cfg.symbol, "interval": iv, "limit": lim})
                r.raise_for_status()
                bars = [kline_to_bar(k) for k in r.json()]
                self.e.backfill(tf, bars[:-1])  # la última vela está abierta: se completa con operaciones en vivo
                st.last_ms, st.connected = int(time.time() * 1000), True
            except (httpx.HTTPError, ValueError) as ex:
                st.error = f"klines {iv}: {type(ex).__name__}"
                log.warning("backfill %s falló: %s", iv, ex)
        # Velas de 5 s y 15 s: se derivan de klines de 1 s de SPOT solo como arranque visual (precio spot ≈ futuros);
        # el motor marca estas temporalidades como 'calentando' hasta acumular 40 velas propias.
        try:
            r = await self.http.get(f"{self.cfg.fut_rest}/futures/data/openInterestHist",
                                    params={"symbol": self.cfg.symbol, "period": "5m", "limit": 288})
            r.raise_for_status()
            for x in r.json():
                self.e.on_oi(int(x["timestamp"]), float(x["sumOpenInterest"]))
        except (httpx.HTTPError, ValueError, KeyError) as ex:
            log.warning("OI histórico falló: %s", ex)

    # ---------- operaciones, liquidaciones, mark price ----------
    async def market_ws(self) -> None:
        s = self.sym
        url = f"{self.cfg.fut_ws_market}/stream?streams={s}@aggTrade/{s}@forceOrder/{s}@markPrice@1s"

        async def on_msg(m: dict) -> None:
            d = m.get("data", m)
            ev = d.get("e")
            if ev == "aggTrade":
                self.e.on_trade(int(d["T"]), float(d["p"]), float(d["q"]), bool(d["m"]), "fut")
            elif ev == "forceOrder":
                o = d["o"]
                px = float(o.get("ap") or 0) or float(o["p"])
                qty = float(o.get("z") or 0) or float(o["q"])
                self.e.on_liquidation(int(o["T"]), o["S"], px, qty, "binance")
            elif ev == "markPriceUpdate":
                self.e.on_mark(int(d["E"]), float(d["p"]), float(d.get("i") or 0), float(d.get("r") or 0), int(d.get("T") or 0))

        await _ws_loop(self.e, "binance_mercado", url, on_msg)

    # ---------- libro de órdenes ----------
    async def _snapshot(self) -> None:
        fut = self.cfg.book_market == "futures"
        url = f"{self.cfg.fut_rest}/fapi/v1/depth" if fut else f"{self.cfg.spot_rest}/api/v3/depth"
        r = await self.http.get(url, params={"symbol": self.cfg.symbol, "limit": 1000})
        r.raise_for_status()
        self.e.book.load_snapshot(r.json())
        self.e.book.resyncs += 1

    async def depth_ws(self) -> None:
        fut = self.cfg.book_market == "futures"
        s = self.sym
        url = f"{self.cfg.fut_ws_public}/stream?streams={s}@depth@100ms" if fut else f"{self.cfg.spot_ws}/stream?streams={s}@depth@100ms"
        book = self.e.book

        async def resync() -> None:
            async with self.resync_lock:
                book.last_u, book.synced = None, False
                self.depth_buf.clear()
                await asyncio.sleep(1.0)        # acumular eventos antes del snapshot (protocolo oficial)
                await self._snapshot()
                buf, self.depth_buf = self.depth_buf, []
                for ev in buf:
                    if not book.apply(ev):
                        log.info("buffer inconsistente tras snapshot; se reintentará")
                        break

        async def on_open() -> None:
            asyncio.get_running_loop().create_task(resync())

        async def on_msg(m: dict) -> None:
            d = m.get("data", m)
            if d.get("e") != "depthUpdate":
                return
            if self.resync_lock.locked() or book.last_u is None:
                self.depth_buf.append(d)
                return
            if not book.apply(d):
                log.info("libro desincronizado: nuevo snapshot")
                asyncio.get_running_loop().create_task(resync())

        await _ws_loop(self.e, "binance_libro", url, on_msg, on_open=on_open)

    # ---------- open interest ----------
    async def oi_poller(self) -> None:
        st = self.e.feed("binance_oi")
        while True:
            try:
                r = await self.http.get(f"{self.cfg.fut_rest}/fapi/v1/openInterest", params={"symbol": self.cfg.symbol})
                r.raise_for_status()
                d = r.json()
                self.e.on_oi(int(d["time"]), float(d["openInterest"]))
                st.connected, st.last_ms, st.error = True, int(time.time() * 1000), ""
                st.msgs += 1
            except (httpx.HTTPError, ValueError, KeyError) as ex:
                st.connected, st.error = False, type(ex).__name__
            await asyncio.sleep(10)

    # ---------- Bybit: liquidaciones completas ----------
    async def bybit_ws(self) -> None:
        sym = self.cfg.symbol

        async def on_msg(m: dict) -> None:
            if m.get("topic") == f"allLiquidation.{sym}":
                for d in m.get("data", []):
                    # Bybit: S = lado de la POSICIÓN cerrada (Buy = largo). Se normaliza al lado de la orden forzada de Binance.
                    side = "SELL" if d.get("S") == "Buy" else "BUY"
                    self.e.on_liquidation(int(d["T"]), side, float(d["p"]), float(d["v"]), "bybit")

        sub = {"op": "subscribe", "args": [f"allLiquidation.{sym}"]}
        await _ws_loop(self.e, "bybit_liq", self.cfg.bybit_ws, on_msg, subscribe=sub, app_ping={"op": "ping"})


async def spot_1s_warmup(engine: Engine, http: httpx.AsyncClient) -> None:
    """Arranque opcional de velas 5s/15s desde klines de 1 s de spot (no usado por defecto)."""
    r = await http.get(f"{engine.cfg.spot_rest}/api/v3/klines", params={"symbol": engine.cfg.symbol, "interval": "1s", "limit": 1000})
    r.raise_for_status()
    bars = [kline_to_bar(k) for k in r.json()][:-1]
    for tf in (5_000, 15_000):
        engine.backfill(tf, resample(bars, tf))
