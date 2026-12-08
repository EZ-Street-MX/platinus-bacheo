"""Servidor web privado (FastAPI). Por defecto escucha solo en 127.0.0.1.

WebSocket /ws:
  {"type":"live"}      cada 250 ms: precio y vela en formación de cada temporalidad (gráficas en tiempo real)
  {"type":"snapshot"}  cada 1 s: señales, libro, mapa de liquidez, presión, liquidaciones, conexiones...
  {"type":"alert"}     al instante cuando se dispara una alerta
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import secrets
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .alerts import paper_stats
from .config import ROOT, Settings
from .engine import CHART_TFS, Engine, now_ms

log = logging.getLogger("btcintel.server")
WEB = ROOT / "web"


def clean(x):
    """JSON estricto: NaN/inf -> null (el navegador no acepta NaN)."""
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if hasattr(x, "item"):   # escalares numpy
        return clean(x.item())
    return x


def dumps(x) -> str:
    return json.dumps(clean(x), separators=(",", ":"))


def create_app(cfg: Settings | None = None) -> FastAPI:
    cfg = cfg or Settings()
    engine = Engine(cfg)
    clients: set[WebSocket] = set()
    queue: asyncio.Queue[str] = asyncio.Queue(maxsize=1000)

    def push(msg: dict) -> None:
        with contextlib.suppress(asyncio.QueueFull):
            queue.put_nowait(dumps(msg))

    engine.alerts.listeners.append(lambda a: push({"type": "alert", "alert": {k: v for k, v in a.items() if k != "snapshot"}}))

    async def broadcaster() -> None:
        while True:
            msg = await queue.get()
            dead = []
            for ws in list(clients):
                try:
                    await asyncio.wait_for(ws.send_text(msg), timeout=2)
                except Exception:  # noqa: BLE001 — cliente lento o cerrado
                    dead.append(ws)
            for ws in dead:
                clients.discard(ws)

    async def ticker() -> None:
        k = 0
        while True:
            await asyncio.sleep(0.25)
            k += 1
            try:
                if k % 4 == 0:
                    snap = engine.tick()
                    push({"type": "snapshot", "data": snap})
                if engine.price == engine.price:
                    bars = {name: (engine.series[tf].bars[-1].as_dict() if engine.series[tf].bars else None)
                            for name, tf in CHART_TFS.items()}
                    push({"type": "live", "t": now_ms(), "price": engine.price, "bars": bars})
            except Exception:  # noqa: BLE001 — el ciclo nunca debe morir
                log.exception("error en ciclo del motor")

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        if cfg.mode == "sim":
            from .feeds.sim import SimFeed
            feed = SimFeed(engine).run()
        else:
            from .feeds.binance import BinanceFeeds
            feed = BinanceFeeds(engine).run()
        tasks = [asyncio.create_task(feed), asyncio.create_task(ticker()), asyncio.create_task(broadcaster())]
        yield
        for t in tasks:
            t.cancel()
        engine.store.flush()

    app = FastAPI(title="BTC Intelligence", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.engine = engine

    @app.middleware("http")
    async def auth(request: Request, call_next):
        if cfg.access_token and not request.url.path.startswith(("/static", "/manifest", "/sw.js")):
            tok = request.query_params.get("token") or request.cookies.get("btci")
            if not (tok and secrets.compare_digest(tok, cfg.access_token)):
                return JSONResponse({"detail": "token requerido"}, status_code=401)
        resp = await call_next(request)
        if cfg.access_token and request.query_params.get("token"):
            resp.set_cookie("btci", cfg.access_token, httponly=True, samesite="strict", max_age=30 * 86400)
        return resp

    app.mount("/static", StaticFiles(directory=WEB), name="static")

    @app.get("/")
    async def index():
        return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/manifest.webmanifest")
    async def manifest():
        return FileResponse(WEB / "manifest.webmanifest", media_type="application/manifest+json")

    @app.get("/sw.js")
    async def sw():
        return FileResponse(WEB / "sw.js", media_type="text/javascript")

    @app.get("/api/health")
    async def health():
        n = now_ms()
        return JSONResponse(clean({"ok": True, "mode": cfg.mode, "price": engine.price,
                                   "feeds": [f.as_dict(n) for f in engine.feeds.values()],
                                   "book_synced": engine.book.synced, "uptime_s": (n - engine.started_ms) // 1000}))

    @app.get("/api/candles")
    async def candles(tf: str = "1m", limit: int = 500):
        if tf not in CHART_TFS:
            raise HTTPException(400, f"tf debe ser uno de {list(CHART_TFS)}")
        return engine.chart(tf, min(limit, 1500))

    @app.get("/api/snapshot")
    async def snapshot():
        return JSONResponse(clean(engine.snapshot(now_ms())))

    @app.get("/api/alerts")
    async def alerts(limit: int = 100):
        return engine.store.recent_alerts(min(limit, 1000))

    @app.get("/api/paper")
    async def paper():
        rows = engine.store.paper_rows(500)
        return {"stats": paper_stats(rows), "trades": rows[:100]}

    @app.get("/api/advisor")
    async def advisor_hist(limit: int = 30):
        return JSONResponse(clean({"current": engine.advice, "history": engine.advisor.history(min(limit, 500)),
                                   "validation": engine.advisor.validation}))

    @app.get("/api/calibration")
    async def calibration():
        return engine.cal or {"estado": "sin calibración: ejecuta el backtest walk-forward (python -m btcintel.backtest)"}

    @app.post("/api/test-alert")
    async def test_alert():
        a = {"type": "prueba", "horizon": None, "dir": 0, "intensity": 0, "t": now_ms(),
             "price": engine.price if engine.price == engine.price else 0.0,
             "title": "Alerta de prueba", "text": "Si ves esto, las notificaciones funcionan."}
        a["id"] = engine.store.insert_alert(a)
        for cb in engine.alerts.listeners:
            cb(a)
        if engine.alerts._tg:
            await engine.alerts._telegram(a)
        return {"ok": True, "telegram": bool(engine.alerts._tg)}

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        if cfg.access_token:
            tok = ws.query_params.get("token") or ws.cookies.get("btci")
            if not (tok and secrets.compare_digest(tok, cfg.access_token)):
                await ws.close(code=4401)
                return
        await ws.accept()
        clients.add(ws)
        try:
            await ws.send_text(dumps({"type": "snapshot", "data": engine.snapshot(now_ms())}))
            while True:
                await ws.receive_text()   # el cliente solo envía pings
        except WebSocketDisconnect:
            pass
        finally:
            clients.discard(ws)

    return app


def main() -> None:
    import uvicorn
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = Settings()
    if cfg.host not in ("127.0.0.1", "localhost"):
        log.warning("Escuchando en %s: la app es accesible desde tu red. Usa BTCI_ACCESS_TOKEN.", cfg.host)
    uvicorn.run(create_app(cfg), host=cfg.host, port=cfg.port, log_level="warning")


if __name__ == "__main__":
    main()
