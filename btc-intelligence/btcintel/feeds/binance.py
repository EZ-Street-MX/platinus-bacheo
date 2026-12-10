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
BYBIT_SUBSCRIBE_TIMEOUT_S = 10


async def _wait_bybit_subscribe_ack(ws) -> None:
    # Se realiza una sola suscripción por conexión. Los pongs y los datos no
    # sustituyen la respuesta pública de Bybit con op=subscribe y success=true.
    while True:
        message = json.loads(await ws.recv())
        if isinstance(message, dict) and message.get("op") == "subscribe":
            if message.get("success") is not True:
                raise RuntimeError("Bybit rechazó la suscripción a liquidaciones")
            return


async def _ws_loop(engine: Engine, name: str, url: str, on_msg, on_open=None, subscribe: dict | None = None,
                   app_ping: dict | None = None, *, require_bybit_ack: bool = False) -> None:
    st = engine.feed(name)
    delay = 1.0
    while True:
        try:
            async with websockets.connect(url, ping_interval=20, ping_timeout=20, max_size=2**23, open_timeout=15) as ws:
                if not require_bybit_ack:
                    st.connected, st.error, delay = True, "", 1.0
                if subscribe:
                    await ws.send(json.dumps(subscribe))
                if require_bybit_ack:
                    try:
                        await asyncio.wait_for(_wait_bybit_subscribe_ack(ws), timeout=BYBIT_SUBSCRIBE_TIMEOUT_S)
                    except asyncio.TimeoutError:
                        raise RuntimeError("Bybit no confirmó la suscripción a liquidaciones") from None
                    st.connected, st.error, delay = True, "", 1.0
                    st.last_ms = int(time.time() * 1000)
                    st.msgs += 1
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


DEPTH_BUF_MAX = 5000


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
        tasks = [self.market_ws(), self.depth_ws(), self.oi_poller(), self.fp_backfill()]
        if self.cfg.use_bybit_liq:
            tasks.append(self.bybit_ws())
        if self.cfg.extra_feeds:   # contexto adicional opcional: sus fallos no afectan a los feeds principales
            from .extra import ExtraFeeds
            tasks.append(ExtraFeeds(self.e, self.http).run())
        await asyncio.gather(*tasks)

    # ---------- histórico inicial (REST) ----------
    async def backfill(self, klines_only: bool = False, lim_cap: int = 1500) -> None:
        st = self.e.feed("rest")
        base = self.cfg.fut_rest
        for iv, tf, lim in (("1m", 60_000, 1500), ("5m", 300_000, 1500), ("15m", 900_000, 1500), ("1h", 3_600_000, 1000),
                           ("4h", 14_400_000, 1000), ("1d", 86_400_000, 500)):
            lim = min(lim, lim_cap)
            try:
                r = await self.http.get(f"{base}/fapi/v1/klines", params={"symbol": self.cfg.symbol, "interval": iv, "limit": lim})
                r.raise_for_status()
                bars = [kline_to_bar(k) for k in r.json()]
                self.e.backfill(tf, bars[:-1])  # la última vela está abierta: se completa con operaciones en vivo
                st.last_ms, st.connected = int(time.time() * 1000), True
            except (httpx.HTTPError, ValueError) as ex:
                st.error = f"klines {iv}: {type(ex).__name__}"
                log.warning("backfill %s falló: %s", iv, ex)
        if klines_only:
            return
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

    async def fp_backfill(self, minutes: int = 60, max_req: int = 60) -> None:
        """Rellena el footprint con aggTrades REST de la última hora (solo footprint, no velas). Peso 20 por petición:
        máx. `max_req` peticiones espaciadas 0,6 s (~2000 de peso/min como tope); se detiene ante 429/418."""
        fp, n = self.e.fp, 0
        start = int(time.time() * 1000) - minutes * 60_000
        try:
            while n < max_req:
                r = await self.http.get(f"{self.cfg.fut_rest}/fapi/v1/aggTrades",
                                        params={"symbol": self.cfg.symbol, "startTime": start, "limit": 1000})
                if r.status_code in (418, 429):
                    log.warning("aggTrades: límite de peso (%s), relleno detenido", r.status_code)
                    return
                r.raise_for_status()
                rows = r.json()
                n += 1
                for d in rows:
                    fp.add(int(d["T"]), float(d["p"]), float(d["q"]), bool(d["m"]), hist=True)
                if len(rows) < 1000 or (fp.live_start is not None and int(rows[-1]["T"]) >= fp.live_start):
                    break
                start = int(rows[-1]["T"]) + 1
                await asyncio.sleep(0.6)
        except (httpx.HTTPError, ValueError, KeyError) as ex:
            log.warning("relleno de footprint falló: %s", ex)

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

        opened = {"n": 0}

        async def on_open() -> None:
            # Tras una reconexión, las velas del corte quedaron planas: se reemplazan con klines oficiales
            opened["n"] += 1
            if opened["n"] > 1:
                asyncio.get_running_loop().create_task(self.backfill(klines_only=True, lim_cap=200))

        await _ws_loop(self.e, "binance_mercado", url, on_msg, on_open=on_open)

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
            if self.resync_lock.locked():       # ya hay un resync en curso: no lanzar otro
                return
            async with self.resync_lock:
                book.last_u, book.synced = None, False
                self.depth_buf.clear()
                delay = 1.0
                while True:                     # reintentar con backoff si el snapshot falla (429/418/5xx/timeout)
                    await asyncio.sleep(delay)  # acumular eventos antes del snapshot (protocolo oficial)
                    try:
                        await self._snapshot()
                        break
                    except Exception as ex:     # noqa: BLE001
                        log.warning("snapshot del libro falló (%s); reintento en %.0f s", ex, min(delay * 2, 60))
                        delay = min(delay * 2, 60)
                        self.depth_buf.clear()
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
                if len(self.depth_buf) < DEPTH_BUF_MAX:   # límite de memoria mientras no hay snapshot
                    self.depth_buf.append(d)
                elif not self.resync_lock.locked():
                    self.depth_buf.clear()
                    asyncio.get_running_loop().create_task(resync())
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
        await _ws_loop(self.e, "bybit_liq", self.cfg.bybit_ws, on_msg, subscribe=sub, app_ping={"op": "ping"},
                       require_bybit_ack=True)


async def spot_1s_warmup(engine: Engine, http: httpx.AsyncClient) -> None:
    """Arranque opcional de velas 5s/15s desde klines de 1 s de spot (no usado por defecto)."""
    r = await http.get(f"{engine.cfg.spot_rest}/api/v3/klines", params={"symbol": engine.cfg.symbol, "interval": "1s", "limit": 1000})
    r.raise_for_status()
    bars = [kline_to_bar(k) for k in r.json()][:-1]
    for tf in (5_000, 15_000):
        engine.backfill(tf, resample(bars, tf))
