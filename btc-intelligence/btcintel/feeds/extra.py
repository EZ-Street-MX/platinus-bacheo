"""Alimentadores de contexto adicional. Solo endpoints PÚBLICOS sin clave; ninguno puede tumbar la aplicación.

Formatos (documentación oficial; ver DECISIONS.md D-extra para lo NO verificado desde la nube sin red a los exchanges):
- Binance USD-M  GET /futures/data/{globalLongShortAccountRatio|topLongShortPositionRatio|takerlongshortRatio|basis}
- Binance SPOT   wss .../stream?streams=btcusdt@aggTrade     (mismo esquema aggTrade: T, p, q, m)
- Coinbase Exchange  wss://ws-feed.exchange.coinbase.com  canal `ticker`
- Deribit        GET /api/v2/public/get_volatility_index_data
Reconexión con espera exponencial; el estado de cada fuente va en engine.feeds con prefijo `x_` (snapshot.extras.salud).
"""
from __future__ import annotations

import asyncio
import logging
import random
import time
from datetime import datetime

import httpx

from .. import extras as ex
from ..engine import Engine
from .binance import _ws_loop

log = logging.getLogger("btcintel.feeds.extra")
FUT_PERIOD_MS = 300_000


def _now() -> int:
    return int(time.time() * 1000)


# ---------------------------------------------------------------- parsers puros (probados con respuestas simuladas)

def parse_futdata(kind: str, rows: list[dict], recv_ms: int) -> list[tuple[int, float]]:
    """Filas de /futures/data/* -> [(t_conocido, valor)] ascendente.
    kind: ls_global | ls_top | taker | basis. `timestamp` = inicio (o fin) del periodo de 5 m, no se sabe cuál con certeza:
    t = min(timestamp + 5 min, instante de recepción) es causal en ambos casos."""
    field = {"ls_global": "longShortRatio", "ls_top": "longShortRatio", "taker": "buySellRatio", "basis": "basisRate"}[kind]
    out = []
    for r in rows:
        try:
            v = float(r[field])
            ts = int(r["timestamp"])
        except (KeyError, TypeError, ValueError):
            continue
        if v != v:
            continue
        out.append((min(ts + FUT_PERIOD_MS, recv_ms), v))
    out.sort()
    return out


def parse_coinbase_ticker(m: dict) -> tuple[int, float] | None:
    """{"type":"ticker","product_id":"BTC-USD","price":"43000.1","time":"2024-01-01T00:00:00.123456Z",...} -> (t_ms, precio)."""
    if m.get("type") != "ticker" or not m.get("price"):
        return None
    try:
        px = float(m["price"])
        ts = int(datetime.fromisoformat(m["time"].replace("Z", "+00:00")).timestamp() * 1000) if m.get("time") else _now()
    except (ValueError, TypeError, KeyError):
        return None
    return (ts, px) if px > 0 else None


def parse_dvol(resp: dict, recv_ms: int) -> list[tuple[int, float]]:
    """{"result":{"data":[[ts_ms, open, high, low, close], ...]}} -> [(ts+60 s si ya cerró, close)]."""
    out = []
    for row in (resp.get("result") or {}).get("data", []):
        try:
            t = int(row[0]) + 60_000          # vela de 1 min: su cierre se conoce 1 min después de su inicio
            c = float(row[4])
        except (IndexError, TypeError, ValueError):
            continue
        if t <= recv_ms and c > 0:
            out.append((t, c))
    out.sort()
    return out


# ---------------------------------------------------------------- alimentadores

class ExtraFeeds:
    def __init__(self, engine: Engine, http: httpx.AsyncClient | None = None):
        self.e = engine
        self.cfg = engine.cfg
        self.sym = self.cfg.symbol
        self.http = http or httpx.AsyncClient(timeout=15)
        self.first = True

    async def run(self) -> None:
        c = self.cfg
        tasks = []
        if c.feed_futdata:
            tasks.append(self.futdata_poller())
        if c.feed_spot:
            tasks.append(self.spot_ws())
        if c.feed_coinbase:
            tasks.append(self.coinbase_ws())
        if c.feed_deribit:
            tasks.append(self.deribit_poller())
        if tasks:
            await asyncio.gather(*tasks)

    async def _poll(self, name: str, step, period_s: float) -> None:
        """Bucle genérico: ejecuta step() cada period_s; ante error, estado + backoff exponencial (respeta Retry-After)."""
        st = self.e.feed(name)
        backoff = 0.0
        while True:
            wait = period_s
            try:
                await step()
                st.connected, st.error, st.last_ms = True, "", _now()
                st.msgs += 1
                backoff = 0.0
            except asyncio.CancelledError:
                raise
            except Exception as ex_:  # noqa: BLE001 — una fuente opcional jamás debe tumbar la app
                st.connected, st.error = False, f"{type(ex_).__name__}: {str(ex_)[:100]}"
                st.reconnects += 1
                backoff = min(max(backoff * 2, 15.0), 900.0)
                wait = backoff
                if isinstance(ex_, httpx.HTTPStatusError):
                    ra = ex_.response.headers.get("Retry-After")
                    if ra and ra.isdigit():
                        wait = max(wait, min(float(ra), 3600.0))
                log.warning("%s falló (%s); reintento en %.0f s", name, st.error, wait)
            await asyncio.sleep(wait + random.random())

    # ---- Binance futures/data (REST, cada 5 min)
    async def futdata_poller(self) -> None:
        eps = (("ls_global", "globalLongShortAccountRatio", ex.K_LS_GLOBAL, "symbol"),
               ("ls_top", "topLongShortPositionRatio", ex.K_LS_TOP, "symbol"),
               ("taker", "takerlongshortRatio", ex.K_TAKER, "symbol"),
               ("basis", "basis", ex.K_BASIS, "pair"))
        n = {"first": True}
        last_ts: dict[str, int] = {}     # timestamp de origen ya procesado por endpoint (evita duplicar la fila más reciente)

        async def step() -> None:
            limit = 500 if n["first"] else 12        # primera vez: ~41 h para tener z-scores; luego solo lo reciente
            err = None
            for kind, ep, key, pname in eps:
                params = {pname: self.sym, "period": "5m", "limit": limit}
                if kind == "basis":
                    params["contractType"] = "PERPETUAL"
                try:
                    r = await self.http.get(f"{self.cfg.fut_rest}/futures/data/{ep}", params=params)
                    r.raise_for_status()
                    rows = [x for x in r.json() if int(x.get("timestamp", 0)) > last_ts.get(kind, 0)]
                    if rows:
                        last_ts[kind] = max(int(x["timestamp"]) for x in rows)
                    for t, v in parse_futdata(kind, rows, _now()):
                        self.e.on_ctx(t, key, v)
                except (httpx.HTTPError, ValueError) as e_:
                    err = e_
                    log.warning("futures/data/%s falló: %s", ep, e_)
                    if isinstance(e_, httpx.HTTPStatusError) and e_.response.status_code in (418, 429):
                        raise                          # límite de peticiones: backoff del bucle
            if err is not None and all(not self.e.x.s[k] for _, _, k, _ in eps):
                raise err
            n["first"] = False

        await self._poll("x_posicionamiento", step, 300)

    # ---- Binance SPOT aggTrade (CVD spot)
    async def spot_ws(self) -> None:
        url = f"{self.cfg.spot_ws}/stream?streams={self.sym.lower()}@aggTrade"

        async def on_msg(m: dict) -> None:
            d = m.get("data", m)
            if d.get("e") == "aggTrade":
                self.e.on_spot_trade(int(d["T"]), float(d["p"]), float(d["q"]), bool(d["m"]))

        await _ws_loop(self.e, "x_spot", url, on_msg)

    # ---- Coinbase Exchange ticker (prima)
    async def coinbase_ws(self) -> None:
        async def on_msg(m: dict) -> None:
            t = parse_coinbase_ticker(m)
            if t:
                self.e.on_cb(*t)

        sub = {"type": "subscribe", "product_ids": [self.cfg.coinbase_product], "channels": ["ticker"]}
        await _ws_loop(self.e, "x_coinbase", self.cfg.coinbase_ws, on_msg, subscribe=sub)

    # ---- Deribit DVOL (REST, cada 5 min)
    async def deribit_poller(self) -> None:
        n = {"first": True}

        async def step() -> None:
            now = _now()
            span = 6 * 3_600_000 if n["first"] else 30 * 60_000
            r = await self.http.get(f"{self.cfg.deribit_rest}/public/get_volatility_index_data",
                                    params={"currency": "BTC", "start_timestamp": now - span, "end_timestamp": now,
                                            "resolution": "60"})
            r.raise_for_status()
            js = r.json()
            if "error" in js:
                raise ValueError(str(js["error"])[:100])
            for t, v in parse_dvol(js, now):
                self.e.on_ctx(t, ex.K_DVOL, v)
            n["first"] = False

        await self._poll("x_deribit", step, 300)
