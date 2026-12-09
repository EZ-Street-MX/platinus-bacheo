"""Conexión a TU cuenta de Binance en SOLO LECTURA: saldo, posiciones, órdenes y movimientos.

Seguridad:
- La clave se lee de variables de entorno (BINANCE_API_KEY / BINANCE_API_SECRET, archivo .env local). Nunca se envía
  al navegador ni se escribe en logs ni en la base de datos.
- Al arrancar se consulta /sapi/v1/account/apiRestrictions: si la clave permite OPERAR, RETIRAR o TRANSFERIR,
  se rechaza y no se usa. Solo se aceptan claves con "Habilitar lectura" únicamente.
- Solo se usan endpoints GET de consulta. Este módulo no contiene ninguna función que cree, modifique o cancele órdenes.
Actualización cada 3 s por REST (peso ≈ 15/min de 2400 permitidos).
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import os
import time
from urllib.parse import urlencode

import httpx

log = logging.getLogger("btcintel.account")

DANGEROUS = ("enableWithdrawals", "enableInternalTransfer", "enableMargin", "enableFutures", "permitsUniversalTransfer",
             "enableSpotAndMarginTrading", "enableVanillaOptions", "enablePortfolioMarginTrading", "enableFixApiTrade")
PERM_TXT = {"enableWithdrawals": "retiros", "enableInternalTransfer": "transferencias internas", "enableMargin": "margen",
            "enableFutures": "operar futuros", "permitsUniversalTransfer": "transferencia universal",
            "enableSpotAndMarginTrading": "operar spot/margen", "enableVanillaOptions": "opciones",
            "enablePortfolioMarginTrading": "portfolio margin", "enableFixApiTrade": "FIX trading"}


def sign(secret: str, params: dict) -> str:
    q = urlencode(params)
    return q + "&signature=" + hmac.new(secret.encode(), q.encode(), hashlib.sha256).hexdigest()


class BinanceAccount:
    def __init__(self, spot_rest: str, fut_rest: str, symbol: str, transport: httpx.AsyncBaseTransport | None = None,
                 key: str | None = None, secret: str | None = None):
        self.key = key if key is not None else os.environ.get("BINANCE_API_KEY", "").strip()
        self._secret = secret if secret is not None else os.environ.get("BINANCE_API_SECRET", "").strip()
        self.spot, self.fut, self.symbol = spot_rest, fut_rest, symbol
        self.http = httpx.AsyncClient(timeout=10, transport=transport)
        self.offset = 0
        self.rejected = False
        self.algo_ok = True
        self.state: dict = {"status": "sin_clave" if not (self.key and self._secret) else "verificando", "msg": "",
                            "updated_ms": 0, "algo_orders_available": False}
        self.trades: list[dict] = []
        self.income: list[dict] = []

    @property
    def configured(self) -> bool:
        return bool(self.key and self._secret)

    async def _get(self, base: str, path: str, params: dict | None = None, signed: bool = True):
        p = dict(params or {})
        if signed:
            p["timestamp"] = int(time.time() * 1000) + self.offset
            p["recvWindow"] = 5000
            url = f"{base}{path}?{sign(self._secret, p)}"
        else:
            url = f"{base}{path}?{urlencode(p)}" if p else f"{base}{path}"
        r = await self.http.get(url, headers={"X-MBX-APIKEY": self.key})
        if r.status_code >= 400:
            try:
                j = r.json()
                raise RuntimeError(f"Binance {r.status_code}: {j.get('msg', '')[:120]} (código {j.get('code')})")
            except ValueError:
                raise RuntimeError(f"Binance {r.status_code}") from None
        return r.json()

    async def check_permissions(self) -> bool:
        st = await self._get(self.fut, "/fapi/v1/time", signed=False)
        self.offset = int(st["serverTime"]) - int(time.time() * 1000)
        rest = await self._get(self.spot, "/sapi/v1/account/apiRestrictions")
        bad = [k for k in DANGEROUS if rest.get(k)]
        if bad:
            self.state = {"status": "rechazada", "updated_ms": int(time.time() * 1000),
                          "algo_orders_available": False, "msg": "Tu clave tiene permisos de " + ", ".join(PERM_TXT[b] for b in bad) +
                                 ". Por seguridad NO se usa. Crea una clave nueva solo con 'Habilitar lectura'."}
            self._secret = ""          # se descarta de memoria
            self.rejected = True
            return False
        if not rest.get("enableReading"):
            self.state = {"status": "rechazada", "msg": "La clave no tiene permiso de lectura.",
                          "updated_ms": int(time.time() * 1000), "algo_orders_available": False}
            return False
        self.state["ip_restricted"] = bool(rest.get("ipRestrict"))
        return True

    async def refresh(self, slow: bool) -> None:
        acc = await self._get(self.fut, "/fapi/v3/account")
        try:   # v2 incluye apalancamiento y tipo de margen; v3 como respaldo
            pr = await self._get(self.fut, "/fapi/v2/positionRisk", {"symbol": self.symbol})
        except RuntimeError:
            pr = await self._get(self.fut, "/fapi/v3/positionRisk", {"symbol": self.symbol})
        params = {"symbol": self.symbol}
        orders = await self._get(self.fut, "/fapi/v1/openOrders", params)
        open_orders = [
            {"type": o.get("type"), "side": o.get("side"), "positionSide": o.get("positionSide"),
             "price": float(o.get("price") or 0), "stopPrice": float(o.get("stopPrice") or 0),
             "qty": float(o.get("origQty") or 0),
             "remainingQty": max(0.0, float(o["origQty"]) - float(o["executedQty"]))
             if o.get("origQty") is not None and o.get("executedQty") is not None else None,
             "reduceOnly": o.get("reduceOnly"),
             "closePosition": o.get("closePosition")} for o in orders
        ]
        # Las órdenes condicionales migraron al servicio Algo.
        algo_orders_available = False
        if self.algo_ok:
            try:
                algo_orders = await self._get(self.fut, "/fapi/v1/openAlgoOrders", params)
                if isinstance(algo_orders, dict):
                    algo_orders = algo_orders.get("orders")
                if isinstance(algo_orders, list) and all(isinstance(order, dict) for order in algo_orders):
                    open_orders += [
                        {"type": o.get("orderType") or o.get("type"), "side": o.get("side"), "positionSide": o.get("positionSide"),
                         "price": float(o.get("price") or 0), "stopPrice": float(o.get("triggerPrice") or o.get("stopPrice") or 0),
                         "qty": float(o.get("quantity") or o.get("origQty") or 0), "reduceOnly": o.get("reduceOnly"),
                         "closePosition": o.get("closePosition"), "algo": True} for o in algo_orders
                    ]
                    algo_orders_available = True
            except (RuntimeError, httpx.RequestError, ValueError, TypeError) as ex:
                if str(ex).startswith(("Binance 400", "Binance 404")):
                    self.algo_ok = False
                log.info("openAlgoOrders no disponible (%s)", type(ex).__name__)
        positions = []
        for p in pr:
            amt = float(p.get("positionAmt", 0))
            if amt == 0:
                continue
            liq = float(p.get("liquidationPrice") or 0)
            positions.append({"symbol": p["symbol"], "positionSide": p.get("positionSide"), "amt": amt, "entry": float(p.get("entryPrice", 0)),
                              "mark": float(p.get("markPrice", 0)), "pnl": float(p.get("unRealizedProfit", 0)),
                              "liq": liq or None, "notional": abs(float(p.get("notional", 0))),
                              "leverage": float(p.get("leverage") or 0) or None,
                              "margin_type": p.get("marginType", ""), "margin": float(p.get("isolatedMargin") or 0) or
                              float(p.get("initialMargin") or 0) or None})
        if slow:
            self.trades = [{"t": int(t["time"]), "side": t["side"], "price": float(t["price"]), "qty": float(t["qty"]),
                            "pnl": float(t.get("realizedPnl", 0)), "fee": float(t.get("commission", 0)),
                            "fee_asset": t.get("commissionAsset", "")}
                           for t in await self._get(self.fut, "/fapi/v1/userTrades", {"symbol": self.symbol, "limit": 50})]
            self.income = [{"t": int(x["time"]), "type": x["incomeType"], "amount": float(x["income"]), "asset": x["asset"],
                            "symbol": x.get("symbol", "")}
                           for x in await self._get(self.fut, "/fapi/v1/income", {"limit": 50})]
        self.state = {
            "status": "ok", "msg": "", "updated_ms": int(time.time() * 1000), "ip_restricted": self.state.get("ip_restricted"),
            "wallet": float(acc.get("totalWalletBalance", 0)), "available": float(acc.get("availableBalance", 0)),
            "unrealized": float(acc.get("totalUnrealizedProfit", 0)), "margin_balance": float(acc.get("totalMarginBalance", 0)),
            "positions": positions,
            "open_orders": open_orders, "algo_orders_available": algo_orders_available,
            "trades": self.trades[::-1][:30], "income": sorted(self.income, key=lambda x: -x["t"])[:30],
        }

    async def run(self) -> None:
        if not self.configured:
            return
        delay = 3.0
        while True:
            try:
                if self.state["status"] in ("verificando", "error"):
                    if not await self.check_permissions():
                        log.warning("Clave de Binance rechazada: %s", self.state["msg"])
                        return
                k = 0
                while True:
                    await self.refresh(slow=(k % 5 == 0))
                    k += 1
                    await asyncio.sleep(3)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 — red/errores de API: reintentar sin exponer la clave
                self.state.update({"status": "error", "msg": str(e)[:200], "algo_orders_available": False})
                log.warning("Cuenta Binance: %s", str(e)[:200])
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60)

    def public(self) -> dict:
        """Estado para la interfaz (nunca incluye la clave)."""
        return {k: v for k, v in self.state.items()} | {"configured": self.configured}
