"""Servidor web privado (FastAPI). Por defecto escucha solo en 127.0.0.1.

WebSocket /ws:
  {"type":"live"}      hasta 10/s (100 ms, solo si cambió): precio y vela en formación de cada temporalidad
  {"type":"book"}      cada 200 ms (si cambió): libro top-14 y desequilibrio
  {"type":"snapshot"}  cada 1 s: señales, libro, mapa de liquidez, presión, liquidaciones, conexiones...
  {"type":"alert"}     al instante cuando se dispara una alerta
  {"type":"fp"}        cada 250 ms (si cambió): footprint de la vela abierta 1m/5m/15m
  {"type":"trade_big"} {"type":"liq"} (real) {"type":"oi"}: al instante
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import secrets
import time

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import footprint as fpm
from . import tools as tl
from . import prefs as pf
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


def _version() -> str:
    """Versión instalada (commit de git y fecha) para que el usuario sepa si tiene lo último."""
    import subprocess
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%h %cd", "--date=format:%Y-%m-%d %H:%M"], cwd=ROOT,
                             capture_output=True, text=True, timeout=3)
        return out.stdout.strip() or "desconocida"
    except (OSError, subprocess.SubprocessError):
        return "desconocida"


VERSION = _version()


def create_app(cfg: Settings | None = None) -> FastAPI:
    cfg = cfg or Settings()
    engine = Engine(cfg)
    clients: dict[WebSocket, asyncio.Queue[str]] = {}   # cola acotada por cliente: si se llena, se descartan los mensajes viejos
    CLIENT_QUEUE = 64

    def push(msg: dict) -> None:
        text = dumps(msg)
        for q in clients.values():
            while True:
                try:
                    q.put_nowait(text)
                    break
                except asyncio.QueueFull:   # cliente lento: tirar lo más viejo, nunca crecer sin límite
                    with contextlib.suppress(asyncio.QueueEmpty):
                        q.get_nowait()

    engine.listeners.append(push)
    engine.alerts.listeners.append(lambda a: push({"type": "alert", "alert": {k: v for k, v in a.items() if k != "snapshot"}}))

    async def ticker() -> None:
        k = 0
        last_live = last_book = None
        last_fp_t, last_fp_v = 0.0, -1
        while True:
            await asyncio.sleep(0.1)   # máx. ~10 mensajes/s de precio/vela (coalescing: solo el último estado)
            k += 1
            try:
                if k % 10 == 0:
                    push({"type": "snapshot", "data": engine.tick()})
                if engine.price == engine.price:
                    bars = {name: (engine.series[tf].bars[-1].as_dict() if engine.series[tf].bars else None)
                            for name, tf in CHART_TFS.items()}
                    live = (engine.price, bars)
                    if live != last_live:   # sin cambios no hay nada que enviar
                        last_live = live
                        push({"type": "live", "t": now_ms(), "price": engine.price, "bars": bars})
                if k % 2 == 0 and engine.book.synced:   # libro top-N cada 200 ms
                    b, a = engine.book.top(14)
                    bk = {"synced": True, "bids": b, "asks": a, "imb_01": round(engine.book.imbalance(0.001), 3),
                          "imb_05": round(engine.book.imbalance(0.005), 3)}
                    if bk != last_book:
                        last_book = bk
                        push({"type": "book", "book": bk})
                if time.monotonic() - last_fp_t >= 0.25 and engine.fp.version != last_fp_v:   # footprint de la vela abierta
                    last_fp_t, last_fp_v = time.monotonic(), engine.fp.version
                    for tf in ("1m", "5m", "15m"):
                        bar = engine.fp.open_bar(tf)
                        if bar:
                            push({"type": "fp", "tf": tf, "bar": bar})
            except Exception:  # noqa: BLE001 — el ciclo nunca debe morir
                log.exception("error en ciclo del motor")

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        if cfg.mode == "sim":
            from .feeds.sim import SimAccount, SimFeed
            feed = SimFeed(engine).run()
            engine.account = SimAccount(engine)
        else:
            from .account import BinanceAccount
            from .feeds.binance import BinanceFeeds
            feed = BinanceFeeds(engine).run()
            engine.account = BinanceAccount(cfg.spot_rest, cfg.fut_rest, cfg.symbol)
        tasks = [asyncio.create_task(feed), asyncio.create_task(ticker()),
                 asyncio.create_task(engine.account.run())]
        from .autotrain import AutoTrainer
        engine.automejora = AutoTrainer(on_cambio=engine.recargar_modelos, mode=cfg.mode)
        if engine.automejora.activo:
            tasks.append(asyncio.create_task(engine.automejora.run()))
        yield
        for t in tasks:
            t.cancel()
        engine.store.flush()

    app = FastAPI(title="BTC Intelligence", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.engine = engine

    def is_local(conn) -> bool:
        """La propia computadora (conexión desde 127.0.0.1 y Host local) no necesita contraseña. El Host se comprueba
        para que una web externa no pueda entrar por DNS rebinding."""
        host = (conn.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
        return (conn.client is not None and conn.client.host in ("127.0.0.1", "::1")
                and host in ("127.0.0.1", "localhost", "::1"))

    @app.middleware("http")
    async def auth(request: Request, call_next):
        local = is_local(request)
        if cfg.access_token and not local and not request.url.path.startswith(("/static", "/manifest", "/sw.js")):
            tok = request.query_params.get("token") or request.cookies.get("btci")
            if not (tok and secrets.compare_digest(tok.encode(), cfg.access_token.encode())):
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
    async def manifest(request: Request):
        # En iPhone/iPad la app instalada en inicio NO comparte cookies con Safari: si quien la instala ya tiene
        # acceso válido, el inicio incluye la contraseña para que la app instalada pueda entrar.
        m = json.loads((WEB / "manifest.webmanifest").read_text(encoding="utf-8"))
        tok = request.cookies.get("btci") or request.query_params.get("token")
        if cfg.access_token and tok and secrets.compare_digest(tok.encode(), cfg.access_token.encode()):
            m["start_url"] = f"/?token={cfg.access_token}"
        return JSONResponse(m, media_type="application/manifest+json")

    @app.get("/sw.js")
    async def sw():
        return FileResponse(WEB / "sw.js", media_type="text/javascript")

    @app.get("/api/health")
    async def health():
        n = now_ms()
        return JSONResponse(clean({"ok": True, "mode": cfg.mode, "price": engine.price, "version": VERSION,
                                   "feeds": [f.as_dict(n) for f in engine.feeds.values()],
                                   "book_synced": engine.book.synced, "uptime_s": (n - engine.started_ms) // 1000}))

    @app.get("/api/candles")
    async def candles(tf: str = "1m", limit: int = 500):
        if tf not in CHART_TFS:
            raise HTTPException(400, f"tf debe ser uno de {list(CHART_TFS)}")
        return engine.chart(tf, max(1, min(limit, 1500)))

    def _tf(tf: str, allowed) -> None:
        if tf not in allowed:
            raise HTTPException(400, f"tf debe ser uno de {list(allowed)}")

    @app.get("/api/footprint")
    async def footprint(tf: str = "1m", limit: int = 100):
        _tf(tf, fpm.TF_STEP)
        return JSONResponse(clean(tl.footprint(engine, tf, max(1, min(limit, 300)))))

    @app.get("/api/vprofile")
    async def vprofile(from_ms: int | None = None, to_ms: int | None = None, step: float | None = None):
        to = to_ms if to_ms is not None else now_ms()
        fr = from_ms if from_ms is not None else to - 86_400_000
        if fr >= to:
            raise HTTPException(400, "from_ms debe ser menor que to_ms")
        return JSONResponse(clean(tl.vprofile(engine, fr, to, step)))

    @app.get("/api/oi")
    async def oi_api(tf: str = "5m", limit: int = 300):
        _tf(tf, tl.OI_TF)
        return JSONResponse(clean(tl.oi(engine, tf, max(1, min(limit, 2000)))))

    @app.get("/api/liquidations")
    async def liquidations(hours: float = 24):
        return JSONResponse(clean(tl.liquidations(engine, max(0.01, min(hours, 48)))))

    @app.get("/api/liqmap")
    async def liqmap(hours: float = 24):
        return JSONResponse(clean(tl.liqmap(engine, max(0.01, min(hours, 24)))))

    @app.get("/api/bigtrades")
    async def bigtrades(hours: float = 24):
        return JSONResponse(clean(tl.bigtrades(engine, max(0.01, min(hours, 24)))))

    @app.get("/api/macd")
    async def macd(tf: str = "1m", limit: int = 300):
        _tf(tf, CHART_TFS)
        return JSONResponse(clean(tl.macd(engine, tf, max(1, min(limit, 1500)))))

    @app.get("/api/snapshot")
    async def snapshot():
        return JSONResponse(clean(engine.snapshot(now_ms())))

    @app.post("/api/analizar")
    async def analizar(forzar: int = 0):
        """Botón "Analizar ahora": devuelve el plan vigente sin moverlo; si no hay (o ?forzar=1), recalcula en este instante."""
        return JSONResponse(clean(engine.analizar(now_ms(), forzar=bool(forzar))))

    @app.get("/api/aprendizaje")
    async def aprendizaje_api():
        """Aprendizaje de errores/aciertos: cobertura y factor del rango, resultado y pesos del plan de Analizar."""
        return JSONResponse(clean(engine.aprendizaje()))

    @app.get("/api/rango")
    async def rango():
        r = engine.rango(now_ms())
        return JSONResponse(clean({"disponible": bool(r), "rango": r, "motivo": None if r else "sin validación real vigente (data/rangecast.json)"}))

    @app.get("/api/alerts")
    async def alerts(limit: int = 100):
        return JSONResponse(clean(engine.store.recent_alerts(max(1, min(limit, 1000)))))

    @app.get("/api/paper")
    async def paper():
        rows = engine.store.paper_rows(500)
        return {"stats": paper_stats(rows), "trades": rows[:100]}

    @app.get("/api/advisor")
    async def advisor_hist(limit: int = 30):
        return JSONResponse(clean({"current": engine.advice, "history": engine.advisor.history(max(1, min(limit, 500))),
                                   "validation": engine.advisor.validation}))

    prefs_path = cfg.db_path.parent / "prefs.json"

    @app.get("/api/prefs")
    async def prefs_get():
        return {**engine.advisor.prefs, "estilos": {k: v["label"] for k, v in pf.STYLES.items()},
                "frecuencias": {k: v["label"] for k, v in pf.FREQS.items()}}

    @app.post("/api/prefs")
    async def prefs_set(request: Request):
        try:
            body = await request.json()
            clean_p = pf.validate({**engine.advisor.prefs, **body} if isinstance(body, dict) else body)   # parcial: conserva lo demás
        except ValueError as ex:   # incluye JSON inválido
            raise HTTPException(400, str(ex)) from ex
        pf.save(prefs_path, clean_p)
        engine.advisor.set_prefs(clean_p)
        engine.advisor._prefs_mtime = prefs_path.stat().st_mtime_ns
        return {**clean_p, "ok": True}

    @app.get("/api/automejora")
    async def automejora():
        """Estado de la auto-mejora de modelos (btcintel/autotrain.py)."""
        return JSONResponse(clean(engine.automejora_vista()))

    @app.post("/api/automejora/ahora")
    async def automejora_ahora(request: Request):
        """Fuerza un ciclo de auto-mejora ahora. Solo desde la propia computadora (localhost)."""
        if not is_local(request):
            return JSONResponse({"detail": "solo localhost"}, status_code=403)
        am = engine.automejora
        ok = bool(am and am.forzar())
        return JSONResponse(clean({"ok": ok, "motivo": None if ok else "desactivado o ya entrenando", "automejora": engine.automejora_vista()}))

    @app.get("/api/prediction")
    async def prediction():
        """Setup de trading (entrada/stop/objetivos) para dibujar en la gráfica; "cono" = formato anterior.
        Cada llamada se guarda (tabla predictions)."""
        return JSONResponse(clean(engine.prediction()))

    @app.get("/api/predictions/stats")
    async def predictions_stats():
        """Historial real: cuántos setups llegaron a tp1 antes que al stop (por escenario)."""
        return JSONResponse(clean(engine.predictions_stats()))

    @app.get("/api/track-record")
    async def track_record():
        """Historial real de decisiones (LONG/SHORT) resueltas con velas; con n<30 no hay % ni R esperado."""
        from . import journal as jn
        engine._track_decision(now_ms())
        return JSONResponse(clean(jn.track_record(engine.store.db)))

    @app.get("/api/journal")
    async def journal_api():
        """Diario automático (solo lectura): operaciones de la cuenta (en sim, la cuenta DEMO) + historial del asistente."""
        from .journal import journal
        a = engine.account.public() if engine.account is not None else {}
        if a.get("status") != "ok":
            return JSONResponse(clean({"ok": False, "demo": bool(a.get("demo")), "msg": a.get("msg") or "Cuenta no conectada.",
                                       "balance": None}))
        bal = a.get("wallet")
        j = journal(a.get("trades", []), a.get("income", []), None, engine.advisor.history(500)["items"], bal)
        return JSONResponse(clean({"ok": True, "demo": bool(a.get("demo")), "balance": bal, "stats": j["stats"],
                                   "mistakes": j["mistakes"], "trips": j["trips"][-20:],
                                   "open_positions": len(a.get("positions", [])), "open_orders": len(a.get("open_orders", []))}))

    @app.get("/api/risk-size")
    async def risk_size(risk_pct: float = 1.0, entry: float = 0.0, stop: float = 0.0, balance: float = 0.0):
        """Tamaño para arriesgar X % del saldo. Con la cuenta conectada usa el saldo real; si no, el `balance` recibido."""
        from .journal import size_by_risk
        if not (0 < risk_pct <= 10):
            raise HTTPException(400, "risk_pct debe estar entre 0 y 10")
        a = engine.account.public() if engine.account is not None else {}
        real = a.get("wallet") if a.get("status") == "ok" else None
        bal = real if real else balance
        r = size_by_risk(bal, risk_pct, entry, stop, engine.cfg.fee_bps, engine.cfg.slippage_bps)
        return JSONResponse(clean({**r, "balance": bal, "balance_real": bool(real)}))

    @app.get("/api/auto-size")
    async def auto_size():
        """Tamaño automático del setup de la decisión vigente (o del principal de Predecir si no hay entrada):
        arriesga prefs.riesgo_pct % del saldo real; sin cuenta, el cálculo es por cada 100 USDT ("sin_cuenta": true)."""
        d = engine.decision or {}
        su = d.get("setup")
        src = "decision"
        if not su:
            pr = engine.prediction()
            esc = next((e for e in (pr.get("escenarios") or []) if e.get("id") == "principal" and e.get("operable")), None)
            su, src = (esc, "prediccion") if esc else (None, None)
        if not su:
            return JSONResponse(clean({"ok": False, "motivo": "Sin setup operable ahora: esperar.", "sin_cuenta": None}))
        r = engine.auto_size(su["entry"], su["stop"], su["tp1"], su.get("tp2"))
        return JSONResponse(clean({**r, "fuente": src, "accion": d.get("accion") if src == "decision" else (
            "LONG" if su["dir"] > 0 else "SHORT"), "entry": su["entry"], "stop": su["stop"], "tp1": su["tp1"], "tp2": su.get("tp2")}))

    @app.get("/api/plan")
    async def plan(margin: float = 100.0, leverage: float = 5.0, side: str = "auto"):
        if not (0 < margin < 10_000_000) or not (1 <= leverage <= 125) or side not in ("auto", "long", "short"):
            raise HTTPException(400, "parámetros inválidos")
        return JSONResponse(clean(engine.plan(margin, leverage, side)))

    @app.get("/api/lan-info")
    async def lan_info(request: Request):
        """Enlace para abrir la app en iPhone/iPad. Solo se entrega a la propia computadora (localhost)."""
        if request.client is None or request.client.host not in ("127.0.0.1", "::1"):
            raise HTTPException(403, "solo disponible desde la computadora que ejecuta el programa")
        url = getattr(cfg, "lan_url", None)
        return {"enabled": bool(url), "url": url,
                "help": None if url else "Inicia con 'Iniciar para iPhone-iPad' (BTCI_LAN=1) para usarlo en tu red wifi."}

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
        if cfg.access_token and not is_local(ws):
            tok = ws.query_params.get("token") or ws.cookies.get("btci")
            if not (tok and secrets.compare_digest(tok.encode(), cfg.access_token.encode())):
                await ws.close(code=4401)
                return
        await ws.accept()
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=CLIENT_QUEUE)

        async def sender() -> None:
            try:
                while True:
                    await asyncio.wait_for(ws.send_text(await q.get()), timeout=2)
            except Exception:  # noqa: BLE001 — cliente lento o cerrado
                with contextlib.suppress(Exception):
                    await ws.close()

        send_task = asyncio.create_task(sender())
        try:
            await ws.send_text(dumps({"type": "snapshot", "data": engine.snapshot(now_ms())}))
            clients[ws] = q
            while True:
                await ws.receive_text()   # el cliente solo envía pings
        except WebSocketDisconnect:
            pass
        finally:
            clients.pop(ws, None)
            send_task.cancel()

    return app


def lan_ip() -> str | None:
    """IP de esta computadora en la red local (no envía tráfico: solo consulta la ruta)."""
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return None


def ensure_token(cfg: Settings) -> str:
    """En modo red local SIEMPRE se exige contraseña de acceso; si no hay, se genera y se guarda en data/."""
    if cfg.access_token:
        return cfg.access_token
    f = cfg.db_path.parent / "access_token.txt"
    if f.exists() and f.read_text().strip():
        tok = f.read_text().strip()
    else:
        tok = secrets.token_urlsafe(18)
        f.write_text(tok)
        with contextlib.suppress(OSError):
            f.chmod(0o600)
    cfg.access_token = tok
    return tok


def main() -> None:
    try:
        _main()
    except KeyboardInterrupt:
        pass
    except BaseException as ex:                # que la ventana muestre un motivo claro y quede guardado
        import traceback
        msg = traceback.format_exc()
        try:
            (ROOT / "data").mkdir(exist_ok=True)
            (ROOT / "data" / "ultimo_error.txt").write_text(msg, encoding="utf-8")
        except OSError:
            pass
        hint = ""
        if isinstance(ex, OSError) and getattr(ex, "errno", None) in (98, 48, 10048, 10013):
            hint = ("\n  El puerto ya está en uso: probablemente BTC Intelligence YA está abierto en otra ventana."
                    "\n  Ciérrala o abre http://127.0.0.1:8000 en el navegador.")
        print("\n" + "=" * 70 + "\n  BTC Intelligence no pudo arrancar: " + str(ex)[:300] + hint +
              "\n  Detalle guardado en data/ultimo_error.txt (no contiene claves)." + "\n" + "=" * 70, flush=True)
        raise SystemExit(1) from None


def _main() -> None:
    import os

    import uvicorn
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # httpx registra URLs completas: contienen el token de Telegram y las firmas de Binance
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    cfg = Settings()
    lan = os.environ.get("BTCI_LAN", "0").lower() in ("1", "true", "si", "sí", "yes")
    if lan:
        cfg.host = "0.0.0.0"
    if cfg.host not in ("127.0.0.1", "localhost"):
        tok = ensure_token(cfg)   # nunca abierto a la red sin contraseña (protege saldo y posiciones)
        ip = lan_ip() or "IP-DE-TU-PC"
        url = f"http://{ip}:{cfg.port}/?token={tok}"
        cfg.lan_url = url
        print("\n" + "=" * 70 + "\n  Abre esto en tu iPhone/iPad (misma red wifi):\n  " + url +
              "\n  (también aparece como código QR en la app de la computadora: Ajustes → Abrir en iPhone/iPad)\n" + "=" * 70 + "\n",
              flush=True)
    local_url = f"http://127.0.0.1:{cfg.port}/"
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sk:      # ¿ya hay otra copia abierta en ese puerto?
        busy = sk.connect_ex(("127.0.0.1", cfg.port)) == 0
    if busy:
        print(f"\n  BTC Intelligence ya está abierto en este puerto. Ábrelo en el navegador: {local_url}"
              "\n  (si no responde, cierra la otra ventana negra y vuelve a iniciar)\n", flush=True)
        if os.environ.get("BTCI_OPEN_BROWSER", "0") == "1":
            import webbrowser
            webbrowser.open(local_url)
        return
    print(f"\n  BTC Intelligence versión {VERSION}\n  BTC Intelligence en esta computadora: {local_url}\n  (deja esta ventana abierta; ciérrala para apagar)\n",
          flush=True)
    if os.environ.get("BTCI_OPEN_BROWSER", "0") == "1":
        import threading
        import urllib.request
        import webbrowser

        def _open_when_ready() -> None:      # abre el navegador solo cuando el servidor ya responde
            for _ in range(120):
                try:
                    urllib.request.urlopen(local_url + "api/health", timeout=1)
                    webbrowser.open(local_url)
                    return
                except OSError:
                    time.sleep(0.5)
        threading.Thread(target=_open_when_ready, daemon=True).start()
    uvicorn.run(create_app(cfg), host=cfg.host, port=cfg.port, log_level="warning")


if __name__ == "__main__":
    main()
