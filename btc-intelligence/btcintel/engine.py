"""Motor central: recibe eventos de los alimentadores, mantiene el estado y calcula señales 1 vez por segundo.

Todo el procesamiento continuo es matemático (numpy); no se usa IA generativa en el camino de datos.
"""
from __future__ import annotations

import bisect
import json
import logging
import time
from collections import deque

from pathlib import Path

import numpy as np

from . import autoplan as ap
from . import extras as ex
from . import footprint as fpm
from . import levels as lv
from . import liqmap as lm
from . import orderflow as of
from .micro_levels import MicroTracker
from . import market as mk
from . import structure as stc
from . import tools as tl
from .advisor import Advisor
from . import setup as stp
from .decision import DecisionEngine
from . import analizar as az
from .bias import DirectionBias, bias_stats, evaluate_changes, projection
from .alerts import AlertManager, paper_stats
from .bars import Bar, BarSeries
from .book import BIN_FRAC, LiquidityTracker, OrderBook
from .config import HORIZONS, ROOT, Settings
from .features import compute
from .journal import size_by_risk
from .learn import load_learned
from .regime import load_weights as load_regime_weights
from .risk import evaluate, position_guidance, position_lines, targets, technical_stop
from .signals import HORIZON_TF, MICRO_W, build_signal, load_calibration
from .storage import Store
from . import feedback as fb

CHART_TFS = {"5s": 5_000, "15s": 15_000, "1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000,
            "4h": 14_400_000, "1d": 86_400_000}
TF_NAME = {v: k for k, v in CHART_TFS.items()}


def bias_validated(path) -> bool:
    """El sesgo solo se llama "comprobado" con un backtest REAL (data/bias_report.json: datos_reales y comprobado)."""
    try:
        r = json.loads(Path(path).read_text())
        if not isinstance(r, dict):
            return False
    except (OSError, ValueError):
        return False
    return bool(r.get("datos_reales") and r.get("comprobado"))


def now_ms() -> int:
    return int(time.time() * 1000)


class FeedStatus:
    def __init__(self, name: str):
        self.name, self.connected, self.last_ms, self.msgs, self.reconnects, self.error = name, False, 0, 0, 0, ""

    def as_dict(self, now: int) -> dict:
        return {"name": self.name, "connected": self.connected, "age_ms": (now - self.last_ms) if self.last_ms else None,
                "msgs": self.msgs, "reconnects": self.reconnects, "error": self.error}


class Engine:
    def __init__(self, cfg: Settings):
        self.cfg = cfg
        self.store = Store(cfg.db_path, "sim" if cfg.mode == "sim" else "binance")
        self.series = {tf: BarSeries(tf, 1500) for tf in CHART_TFS.values()}
        self.book = OrderBook(cfg.book_market)
        self.liq_tracker = LiquidityTracker(cfg.wall_k, cfg.wall_min_usd)
        self.sizes: deque[float] = deque(maxlen=5000)
        self.big_trades: deque[dict] = deque(maxlen=300)
        self.liqs: deque[dict] = deque(maxlen=500)
        self.oi: deque[tuple[int, float]] = deque(maxlen=2000)
        self.funding: dict = {}
        self.fp = fpm.Footprint()                      # footprint 1m, 24 h (footprint.py)
        self.listeners: list = []                      # callbacks(msg: dict) para eventos al instante (servidor -> WS)
        self.big_hist: deque[dict] = deque(maxlen=5000)   # operaciones grandes (24 h)
        self.liq_real: deque[dict] = deque(maxlen=20000)  # liquidaciones REALES recibidas (48 h)
        self.oi_hist: deque[tuple[int, float]] = deque(maxlen=30000)
        self.liq_map: dict | None = None               # último mapa ESTIMADO
        self.liq_hist: deque[dict] = deque(maxlen=1440)   # snapshots del mapa estimado, 1 por minuto, 24 h
        self._liq_snap_t = 0
        self.price = float("nan")
        self.price_hist: deque[tuple[int, float]] = deque(maxlen=8000)  # (t, precio) cada segundo, ~2.2 h
        self.sweep: dict | None = None
        self.heat_step = 0.0
        self.recent_trades: deque[tuple[int, float, bool]] = deque(maxlen=20000)  # (t, usd, sell)
        self.feeds: dict[str, FeedStatus] = {}
        self.signals: dict[str, dict] = {}
        self.heat_col: dict = {}
        self.alerts = AlertManager(cfg, self.store)
        self.advisor = Advisor(cfg, self.store, prefs_path=cfg.db_path.parent / "prefs.json")
        self.bias = self._restore_bias()
        self.direction: dict = {}
        self._bias_step: int | None = None
        self._bias_saved = len(self.bias.changes)
        self._bias_json: str | None = None
        self._bias_stats: dict | None = None
        self.account = None   # se asigna en el arranque (BinanceAccount o SimAccount)
        self._pos_state = None
        self._bias_state: dict = {}  # (lado, entrada), stops: para detectar cuándo abres/cierras tu operación
        self.advice: dict = {}
        self.decisor = DecisionEngine()
        self.of_usar = of.cargar_flag()          # data/orderflow.json {"usar","datos_reales"}: sin él el flujo solo da razones
        self.orderflow: dict | None = None
        self._of_min = 0
        self.micro_tr = MicroTracker()
        self.micro: dict = {}
        self.decision: dict = self.decisor.view()
        self.plan_boton: dict | None = None     # plan de "Analizar ahora" (fijo hasta nueva pulsación; seguir() anota stop/objetivo)
        self.advisor.listeners.append(self._advice_alert)
        self.cal = load_calibration(cfg.calibration_path)
        self.regime_w = load_regime_weights(ROOT / "data" / "regime_weights.json")   # identidad si no validado
        self.learned = load_learned()
        try:                                   # volatilidad esperada: solo si data/volmodel.json está validado (usar=true)
            self.volmodel = json.loads((ROOT / "data" / "volmodel.json").read_text())
            if not isinstance(self.volmodel, dict):
                self.volmodel = None
        except (OSError, ValueError):
            self.volmodel = None          # data/weights.json; build_signal lo usa solo si validado y fuente real
        try:                                   # rango esperado: data/ solo si es de la versión de ajuste actual y no más viejo que el validado
            from .modelos import elegir
            self.rangecast = elegir("rango")[0]
        except Exception:  # noqa: BLE001
            self.rangecast = None
        self.automejora = None          # autotrain.AutoTrainer (lo asigna el servidor; None en sim/desactivado)
        self._rango: tuple[int, dict | None] = (0, None)
        self._sem: tuple[int, dict | None] = (0, None)
        self._sem_cfg: dict | None = None
        self._fb_fact: dict = {}
        self.ctx_trades: deque[tuple[int, float, float, bool]] = deque(maxlen=20000)  # (t, precio, qty_btc, venta) para liqmap
        self.ctx: dict = {"niveles": [], "sesion": None, "next_funding_min": None, "liquidaciones_estimadas": None,
                          "icebergs": [], "estructura": None}
        self._ctx_t = {"niveles": 0, "liq": 0, "rec": 0}
        self._ctx_levels: dict | None = None
        self._nk: dict | None = None
        self._nk_bar = -1
        self._ctx_mag: dict | None = None
        self._ctx_struct_bar = None
        self.x = ex.ExtraState()               # contexto adicional (extras.py); vacío si los feeds están apagados
        self.last_book_rec = 0
        self.last_bins_rec = 0
        self.last_sig_rec: dict[str, int] = {}
        self.started_ms = now_ms()

    def now(self) -> int:
        return now_ms()

    def _emit(self, msg: dict) -> None:
        for cb in self.listeners:
            try:
                cb(msg)
            except Exception:  # noqa: BLE001 — un oyente roto no debe frenar el motor
                pass

    def feed(self, name: str) -> FeedStatus:
        if name not in self.feeds:
            self.feeds[name] = FeedStatus(name)
        return self.feeds[name]

    # ---------- entrada de eventos ----------
    def on_trade(self, ts: int, price: float, qty: float, buyer_is_maker: bool, mkt: str = "fut") -> None:
        self.price = price
        for s in self.series.values():
            s.add_trade(ts, price, qty, buyer_is_maker)
        self.fp.add(ts, price, qty, buyer_is_maker)
        usd = price * qty
        self.recent_trades.append((ts, usd, buyer_is_maker))
        self.ctx_trades.append((ts, price, qty, buyer_is_maker))
        if mkt == "fut":
            self.x.on_perp(ts, usd, buyer_is_maker)
        # Barridos: una orden grande se ejecuta como varias operaciones consecutivas del mismo lado (idea de OpenBook).
        sw = self.sweep
        if sw and sw["sell"] == buyer_is_maker and ts - sw["t_last"] <= 100:
            sw["qty"] += qty
            sw["usd"] += usd
            sw["t_last"] = ts
            sw["p_last"] = price
            sw["fills"] += 1
        else:
            if sw:
                self._close_sweep(sw)
            self.sweep = {"t": ts, "t_last": ts, "price": price, "p_last": price, "qty": qty, "usd": usd,
                          "sell": buyer_is_maker, "fills": 1}
        if self.cfg.record_trades:
            self.store.add("trades", (ts, price, qty, int(buyer_is_maker), mkt))

    # ---------- contexto adicional (no tocan velas ni precio) ----------
    def on_spot_trade(self, ts: int, price: float, qty: float, buyer_is_maker: bool) -> None:
        """aggTrade SPOT: solo alimenta el CVD spot (on_trade con mkt='spot' sí mezclaría el spot en las velas)."""
        self.x.on_spot(ts, price, price * qty, buyer_is_maker)

    def on_cb(self, ts: int, price: float) -> None:
        self.x.on_cb(ts, price)

    def on_ctx(self, t: int, key: str, v: float) -> bool:
        """Dato de contexto con t = instante en que ya era conocido. Se graba solo si es nuevo en su serie."""
        if key in self.x.s and self.x.add(key, t, v):
            self.store.add_ctx(t, key, v)
            return True
        return False

    def _extras_tick(self, now: int) -> None:
        for t, pn, pt, sn, st in self.x.close_minutes(now):
            for k, v in zip(ex.K_FLOW, (pn, pt, sn, st)):
                self.store.add_ctx(t, k, v)
        p = self.x.sample_premium(now, self.price)
        if p:
            self.store.add_ctx(p[0], ex.K_PREM, p[1])

    def extras_health(self, now: int) -> dict:
        """Estado de las fuentes de contexto (NO bloquea operar: son opcionales)."""
        return {n: ("ok" if f.connected and f.last_ms and now - f.last_ms < 600_000 else "sin datos")
                for n, f in self.feeds.items() if n.startswith("x_")}

    def _close_sweep(self, sw: dict) -> None:
        self.sizes.append(sw["usd"])
        if sw["usd"] >= self.big_threshold():
            self.big_trades.append({"t": sw["t"], "price": sw["price"], "p_last": sw["p_last"], "qty": round(sw["qty"], 4),
                                    "usd": round(sw["usd"]), "sell": sw["sell"], "fills": sw["fills"]})
            item = tl.big_item(sw)
            self.big_hist.append(item)
            if self.listeners:
                self._emit({"type": "trade_big", "item": item})

    def big_threshold(self) -> float:
        if len(self.sizes) < 500:
            return max(self.cfg.big_trade_min_usd, 1e6)
        return max(self.cfg.big_trade_min_usd, float(np.percentile(self.sizes, 99.5)))

    def on_liquidation(self, ts: int, side: str, price: float, qty: float, venue: str = "binance") -> None:
        """side = lado de la orden forzada: SELL = largo liquidado (presión bajista)."""
        x = {"t": ts, "side": side, "price": price, "qty": qty, "usd": price * qty, "venue": venue}
        self.liqs.append(x)
        item = tl.liq_item(x)
        self.liq_real.append(item)
        if self.listeners:
            self._emit({"type": "liq", "item": item})
        self.store.add("liquidations", (ts, side, price, qty, x["usd"], venue))

    def on_oi(self, ts: int, oi: float) -> None:
        self.oi.append((ts, oi))
        self.oi_hist.append((ts, oi))
        if self.listeners:
            px = self.price if self.price == self.price else None
            self._emit({"type": "oi", "point": [ts, oi, oi * px if px else None]})
        self.store.add("oi", (ts, oi))

    def on_mark(self, ts: int, mark: float, idx: float, rate: float, next_t: int) -> None:
        prev = self.funding.get("t", 0)
        self.funding = {"t": ts, "mark": mark, "index": idx, "rate": rate, "next_t": next_t}
        if ts - prev >= 60_000:
            self.store.add("funding", (ts, mark, idx, rate, next_t))

    def backfill(self, tf_ms: int, bars: list[Bar]) -> None:
        s = self.series[tf_ms]
        s.repair(bars)                 # tras una reconexión: reemplaza las velas planas del corte
        for b in bars:
            s.merge_bar(b)
        if bars and self.price != self.price:
            self.price = bars[-1].c

    # ---------- ciclo de 1 s ----------
    def tick(self) -> dict:
        now = now_ms()
        if self.price != self.price:
            return self.snapshot(now)
        self.price_hist.append((now, self.price))
        walls = self.liq_tracker.update(self.book, now, self.price) if self.book.synced else []
        self._extras_tick(now)
        try:
            self._context_tick(now)
            self._bias_tick(now)
            self._orderflow_tick(now)
            self._micro_tick(now)
            self._trend_tick(now)
            self._cambio_tick(now)
        except Exception:  # noqa: BLE001 — contexto informativo: nunca debe romper el ciclo
            import logging
            logging.getLogger("btcintel.engine").exception("error en contexto")
        price_1h_ago = self._price_at(now - 3_600_000)
        sigs = {}
        for h, tf in HORIZON_TF.items():
            arr = self.series[tf].arrays(last=600)
            f = compute(arr) if len(arr["c"]) >= 40 else None
            w = MICRO_W[h]
            atr_px = float(f.atr[-1]) if f is not None and f.atr[-1] == f.atr[-1] else 0.0
            win = HORIZONS[h] * 2
            ref = self._price_at(now - win) or self.price
            micro = (self.x.live_evidence(now, max(win, 300_000), w) + mk.book_evidence(self.book, w["book"])
                     + mk.wall_evidence(self.liq_tracker, self.book.mid(), atr_px, now, w["walls"])
                     + mk.trades_evidence(list(self.big_trades), now, max(win, 30_000), w["big"])
                     + mk.liquidation_evidence(list(self.liqs), now, max(win, 60_000),
                                               self.cfg.liq_cascade_usd * (1 if h in ("30s", "1m") else 2), w["liq"])
                     + mk.oi_evidence(list(self.oi), self.price / ref - 1, now, max(win, 300_000), w["oi"])
                     + mk.funding_evidence(self.funding.get("rate"), w["fund"]))
            extra = {"supports": [x.price for x in walls if x.side == "bid"],
                     "resistances": [x.price for x in walls if x.side == "ask"]}
            sigs[h] = build_signal(h, f, micro, extra, self.cal, self.learned, "sim" if self.cfg.mode == "sim" else "real",
                                   self.regime_w)
        self._steady_bias(now, sigs)
        self.signals = sigs
        self._record(now)
        self.alerts.evaluate(now, self.price, sigs, {"funding": self.funding.get("rate"),
                                                     "oi": self.oi[-1][1] if self.oi else None,
                                                     "chg_1h_pct": round((self.price / price_1h_ago - 1) * 100, 3) if price_1h_ago else None})
        ok, note = self.data_health(now)
        self.advice = self.advisor.update(now, self.price, sigs, ok, note, self.advice_ctx())
        try:
            self._bias_tick(now)
            self.decision = self.decisor.update(now, self.price, self.direction or {}, self.advice,
                                                lambda: self._build_setup(now), self.auto_size_setup,
                                                flujo=self.orderflow, usar_flujo=self.of_usar)
            self._track_decision(now)
            self._plan_track(now)
            self._auto_tick(now)
            self._fb_tick(now)
        except Exception:  # noqa: BLE001 — la decisión nunca debe romper el ciclo
            logging.getLogger("btcintel.engine").exception("error en decisión")
        self._position_alerts(now)
        self._detect_position_changes(now)
        self.alerts.track(now, self.price)
        if time.time() - self.store.last_flush >= 2:
            try:
                self.store.flush()
            except Exception:  # noqa: BLE001 — SQLite bloqueada/disco lleno no debe congelar la UI
                self.store.last_flush = time.time()
                logging.getLogger("btcintel.engine").exception("error guardando en SQLite")
        return self.snapshot(now)

    # ---------- sesgo direccional (bias.py): LONG / SHORT / SIN VENTAJA persistente ----------
    def _restore_bias(self) -> DirectionBias:
        db = self.store.db
        try:
            row = db.execute("SELECT v FROM bias_state WHERE k='st'").fetchone()
            ch = [{"t": r[0], "dir": r[1], "price": r[2], "score": r[3], "event": r[4]}
                  for r in db.execute("SELECT t, dir, price, score, event FROM bias_changes ORDER BY t")]
            if row:
                return DirectionBias.from_dict({"st": json.loads(row[0]), "changes": ch})
            if ch:
                return DirectionBias.from_dict({"changes": ch})
        except Exception:  # noqa: BLE001 — un estado dañado no debe impedir arrancar
            pass
        return DirectionBias()

    def _bias_series(self) -> dict:
        return {"1h": self.series[3_600_000].arrays(), "15m": self.series[900_000].arrays(),
                "1m": self.series[60_000].arrays()}

    def _bias_tick(self, now: int) -> None:
        step = now // 900_000
        if step == self._bias_step and self.direction:
            return
        sb = self._bias_series()
        out = self.bias.update(now, sb, {"funding": self.funding.get("rate")})
        self._bias_step = step
        db = self.store.db
        for c in self.bias.changes[self._bias_saved:]:
            db.execute("INSERT INTO bias_changes(t, dir, price, score, event) VALUES(?,?,?,?,?)",
                       (c["t"], c["dir"], c["price"], c["score"], c.get("event")))
        stj = json.dumps(self.bias.st, default=float)
        if len(self.bias.changes) != self._bias_saved or stj != self._bias_json:
            db.execute("INSERT OR REPLACE INTO bias_state(k, v) VALUES('st', ?)", (stj,))
            db.commit()
            self._bias_json, self._bias_saved = stj, len(self.bias.changes)
            self._bias_stats = None
        if self._bias_stats is None or step % 4 == 0:   # estadísticas de cambios pasados: se recalculan cada hora
            try:
                evals = evaluate_changes(self.bias.changes, sb["15m"])
                st = bias_stats(evals)
                b24 = st["24h"]["todos"]
                self._bias_stats = {"por_horizonte": st, "resumen": {
                    "horizonte": "24h", "meta": "+1 % antes que -1 %", "n": b24["aciertos"] + b24["fallos"],
                    "aciertos": b24["aciertos"], "cambios_totales": len(self.bias.changes)}}
            except Exception:  # noqa: BLE001
                self._bias_stats = {"por_horizonte": {}, "resumen": {"n": 0, "aciertos": 0, "cambios_totales": 0}}
        self.direction = {**out, "estadisticas": self._bias_stats, "validado": bias_validated(ROOT / "data" / "bias_report.json")}

    def _micro_tick(self, now: int) -> None:
        """snapshot.micro: zonas S/R de 1m y 5m, recalculadas solo al cerrar cada vela."""
        ab = (self.orderflow or {}).get("absorcion") or []
        a = self.series[60_000].arrays(last=1500)
        self.micro = self.micro_tr.update(a, now, [{"precio": z["precio"]} for z in ab], list(self.liq_real)[-2000:])

    def _trend_tick(self, now: int) -> None:
        """snapshot.tendencia_linea: trendlines.TrendTracker, solo al cerrar cada vela 5m (histéresis dentro del tracker).
        Guía visual: sin ventaja comprobada salvo lo que diga btcintel/validated/trendlines.json (docs/research/trendlines.md)."""
        from . import trendlines as tl
        a = self.series[300_000].arrays(last=400)
        ok = a["t"] + 300_000 <= now
        if not ok.any() or int(a["t"][ok][-1]) == self.__dict__.get("_tl_bar"):
            return
        self._tl_bar = int(a["t"][ok][-1])
        tr = self.__dict__.get("_tl_tr") or tl.TrendTracker()
        self._tl_tr = tr
        out = tr.update(a["t"][ok], a["h"][ok], a["l"][ok], a["c"][ok], self._sigma_pp(now, 15))
        self._tl = {**out, "estadistica": tl.estadistica()} if out else None

    def _cambio_tick(self, now: int) -> None:
        """snapshot.cambio: marcas de posible giro (btcintel/cambio.py), solo al cerrar cada vela 1m. Qué se muestra y su texto
        medido lo fija btcintel/validated/cambio.json (docs/research/cambio.md: 0/6 con ventaja -> solo confluencia, visual)."""
        from . import cambio as cb
        a = self.series[60_000].arrays()
        ok = a["t"] + 60_000 <= now
        if not ok.any() or int(a["t"][ok][-1]) == self.__dict__.get("_cb_bar"):
            return
        self._cb_bar = int(a["t"][ok][-1])
        bars = {k: a[k][ok] for k in ("t", "o", "h", "l", "c", "v")}
        p = self.series[3_600_000].arrays()
        pok = p["t"] + 3_600_000 <= now
        nk = (self.ctx.get("nivel_clave") or {}).get("precio")
        self._cambio = cb.marcas(bars, self._sigma_pp(now, 15), nk, {k: p[k][pok] for k in ("t", "h", "l")})

    def _orderflow_tick(self, now: int) -> None:
        """Features de flujo al cerrar cada vela de 1m (barato); snapshot["orderflow"]."""
        mn = now // 60_000
        if mn == self._of_min:
            return
        self._of_min = mn
        por_tf = {}
        for tf in ("1m", "5m", "15m"):
            a = self.series[fpm.TF_MS[tf]].arrays(last=240)
            n = len(a["c"]) - (1 if len(a["t"]) and a["t"][-1] + fpm.TF_MS[tf] > now else 0)     # solo velas cerradas
            a = {k: v[:n] for k, v in a.items()}
            if n < 20:
                continue
            fb = self.fp.bars_tf(tf, 8) if self.fp.first_ms is not None else []
            fb = [b for b in fb if b["t"] + fpm.TF_MS[tf] <= now]
            por_tf[tf] = of.compute_tf(a, fp_bars=fb or None, big=list(self.big_trades), oi=list(self.oi_hist),
                                       liq=list(self.liq_real), magnets=getattr(self, "_ctx_mag", None), now_ms=now,
                                       tf_ms=fpm.TF_MS[tf], price=self.price)
        self.orderflow = {**of.agregar(por_tf), "t": now, "usa_decision": self.of_usar} if por_tf else None

    def _build_setup(self, now: int, sb: dict | None = None) -> dict:
        """Setup de setup.py (el MISMO para /api/prediction y para la decisión)."""
        key_lv = lv.key_levels(self.series[60_000].arrays(), now)["levels"]
        if not hasattr(self, "_setup_cache"):
            self._setup_cache = {}
        zf = (self.orderflow or {}).get("zonas") if self.of_usar else None
        return stp.build_setup_fijo(self._setup_cache, self.direction, sb or self._bias_series(), self.price, now, key_lv,
                               getattr(self, "_ctx_mag", None), self.cfg.fee_bps, self.cfg.slippage_bps, zonas_flujo=zf,
                               analizar=self.plan_boton)

    def auto_size(self, entry: float, stop: float, tp1: float, tp2: float | None = None) -> dict:
        """Tamaño automático: arriesga riesgo_pct % (prefs, 0.25-2) del saldo real; sin cuenta, por cada 100 USDT."""
        a = self.account.public() if self.account is not None else {}
        real = a.get("wallet") if a.get("status") == "ok" else None
        sin = not real
        bal = float(real) if real else 100.0
        rp = float((self.advisor.prefs or {}).get("riesgo_pct", 1.0))
        r = size_by_risk(bal, rp, entry, stop, self.cfg.fee_bps, self.cfg.slippage_bps,
                         qty_step=1e-6 if sin else 0.001)      # sin cuenta es un cálculo hipotético: sin redondeo al lote
        base = {"ok": False, "sin_cuenta": sin, "balance_usdt": round(bal, 2), "por_cada_usdt": 100.0 if sin else None,
                "riesgo_pct": rp, "warnings": r.get("warnings", [])}
        if not r.get("ok"):
            return base
        ev = evaluate(1.0, 1.0, r["side"], entry, stop, tp1, tp2 or tp1, self.cfg.fee_bps, self.cfg.slippage_bps)
        rec = int(ev["rec_leverage"])
        lev = max(1, min(int(r["leverage"]), rec))
        margin = r["notional"] / lev
        ev = evaluate(margin, lev, r["side"], entry, stop, tp1, tp2 or tp1, self.cfg.fee_bps, self.cfg.slippage_bps,
                      available=None if sin else a.get("available"))
        warns = list(r["warnings"]) + ([w for w in ev["warnings"] if w not in r["warnings"]])
        return {**base, "ok": True, "qty": r["qty"], "qty_btc": r["qty"], "notional": r["notional"], "margen_usdt": round(margin, 2),
                "apalancamiento": lev, "apalancamiento_max_rec": rec, "perdida_usdt": ev["loss_usdt"],
                "ganancia_usdt": ev["gain1_usdt"], "ganancia_tp1_usdt": ev["gain1_usdt"], "ganancia_tp2_usdt": ev["gain2_usdt"] if tp2 else None,
                "liq": ev["liq"], "warnings": warns}

    def auto_size_setup(self, su: dict) -> dict:
        return self.auto_size(su["entry"], su["stop"], su["tp1"], su.get("tp2"))

    def prediction(self, now: int | None = None) -> dict:
        """Setup de trading (setup.py) para dibujar en la gráfica; el formato viejo (cono) va en la clave "cono".
        Cada escenario se guarda (tabla predictions) para medir después si llegó al objetivo o al stop."""
        now = now or now_ms()
        if self.price != self.price:
            return {"disponible": False, "motivo": "Aún no hay datos del mercado."}
        self._bias_tick(now)
        sb = self._bias_series()
        cono = projection(self.direction, sb, self.volmodel if self.cfg.mode != "sim" else None, now_ms=now)
        if not cono.get("disponible"):
            return cono
        cono["validado_real"] = bool(self.direction.get("validado"))
        out = self._build_setup(now, sb)
        if not out.get("disponible"):
            return out
        out["validado_real"] = cono["validado_real"]
        out["cono"] = cono
        self.evaluate_predictions(now)
        db = self.store.db
        for e in out["escenarios"]:
            e["row_id"] = db.execute(
                "INSERT INTO predictions(t, price, dir, target, invalidation, source, validated, grp, scenario, tipo, trigger,"
                " entry, stop, tp1, tp2, operable, status, detail) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (now, out["price"], e["dir"], e["tp1"], e["stop"], "setup", int(out["validado_real"]), now, e["id"], e["tipo"],
                 e["trigger"], e["entry"], e["stop"], e["tp1"], e["tp2"], int(e["operable"]),
                 ("pendiente" if e["tipo"] != "ahora" else "abierta") if e["operable"] else "no_operar",
                 json.dumps({"stop_reason": e["stop_reason"], "tp_reasons": e["tp_reasons"], "motivo": e["motivo"]}))).lastrowid
        db.commit()
        out["id"] = out["escenarios"][0]["row_id"]
        out["stats"] = self.predictions_stats(now)
        return out

    # ---------- botón "Analizar ahora" (analizar.py) ----------
    def _atr5(self, now: int) -> float | None:
        from .micro_levels import _agg, _atr
        a = self.series[60_000].arrays(last=400)
        n = int((a["t"] + 60_000 <= now).sum())
        v = _atr(_agg({k: x[:n] for k, x in a.items()}, 5)) if n >= 30 else float("nan")
        return v if v == v and v > 0 else None

    def _close5(self, now: int, since: int = 0) -> float | None:
        """Cierre de la última vela 5m CERRADA que abrió en/después de `since` (None si aún no hay una)."""
        a = self.series[300_000].arrays(last=3)
        ok = (a["t"] + 300_000 <= now) & (a["t"] >= since)
        return float(a["c"][ok][-1]) if ok.any() else None

    def _prob_rango(self, now: int, tp1: float, stop: float) -> dict | None:
        """Prob. calibrada (rangecast validado, real) de tocar obj. 1 y stop en 1 h; None si no hay validación vigente."""
        if not self.rango(now):
            return None
        from .rangecast import forecast
        r = forecast(self.series[60_000].arrays(last=3000), self.rangecast, self.cfg.symbol, float(self.price), {"obj1": tp1, "stop": stop})
        t = ((r or {}).get("horizontes", {}).get("1h") or {}).get("toque") or {}
        if "obj1" not in t or "stop" not in t:
            return None
        return {"p_obj1": round(t["obj1"]["prob"] * 100), "p_stop": round(t["stop"]["prob"] * 100), "horizonte": "1h", "calibrado": True}

    def _velas_cerradas(self, now: int, n: int = 1500) -> dict:
        """Velas 1m CERRADAS (t,o,h,l,c) para la guarda de impulso de analizar (docs/research/guarda_impulso.md)."""
        a = self.series[60_000].arrays(last=n + 1)
        ok = a["t"] + 60_000 <= now
        return {k: a[k][ok] for k in ("t", "o", "h", "l", "c")}

    def _sigma_pp(self, now: int, horizonte_min: int) -> float | None:
        """sigma del horizonte de primer_paso (HAR de su tabla, sin factor conformal; NO rangecast) con velas 1m cerradas."""
        from . import primer_paso as pp
        a = self.series[60_000].arrays(last=3000)
        ok = a["t"] + 60_000 <= now
        return pp.sigma_horizonte({k: a[k][ok] for k in ("t", "h", "l", "c")}, horizonte_min, self.cfg.symbol)

    def _posicion_abierta(self) -> dict | None:
        """{"side", "entrada", "stop"} de la posición real abierta en este símbolo (cuenta de solo lectura) o None."""
        try:
            if self.account is None or not getattr(self.account, "configured", False):
                return None
            a = self.account.public()
            if a.get("status") != "ok":
                return None
            pos = next((p for p in a.get("positions", []) if p["symbol"] == self.cfg.symbol and p.get("amt")), None)
            if not pos:
                return None
            side = 1 if pos["amt"] > 0 else -1
            stops = [ln["price"] for ln in position_lines(pos, a.get("open_orders", [])) if ln["kind"] == "stop"]
            st = min(stops, key=lambda x: abs(x - float(self.price))) if stops else None
            return {"side": side, "entrada": float(pos["entry"]), "stop": st}
        except Exception:  # noqa: BLE001 — la guía de posición es accesoria
            return None

    def analizar(self, now: int | None = None, forzar: bool = False) -> dict:
        """Recalcula YA y deja el plan fijo en self.plan_boton. Si ya hay un plan con entrada vigente (sin resolver, sin caducar
        y con el mismo estado de posición), lo DEVUELVE TAL CUAL: los niveles no se mueven al volver a pulsar (forzar=True recalcula)."""
        now = now or now_ms()
        if self.price != self.price:
            return {"disponible": False, "motivo": "Aún no hay datos del mercado."}
        pb = self.plan_boton
        if not forzar and pb and pb.get("disponible") and pb.get("vigente", True) and not pb.get("no_entres") \
                and pb.get("modo") != "posicion" and not self._posicion_abierta():   # la guía de tu posición sí se recalcula siempre
            az.seguir(pb, float(self.price), self._close5(now, int(pb.get("t") or now)), now)
            if pb.get("vigente", True):
                pb["mantenido"] = True
                return pb
        plan = self._calc_plan(now)
        if plan.get("disponible"):
            self._adoptar(plan, now)
        plan["mantenido"] = False
        self.plan_boton = plan
        return plan

    def _calc_plan(self, now: int) -> dict:
        """Plan scalp con los datos de ahora (sin guardarlo ni mostrarlo)."""
        self._bias_tick(now)
        c, r = self.ctx or {}, self.rango(now) or {}
        sem = self.semaforo(now)
        h1 = (r.get("horizontes") or {}).get("1h") or {}
        up = [((c.get(k) or {}).get("precio"), f"{n}") for k, n in (("nivel_clave", "nivel clave"), ("resistencia", "resistencia"))]
        dn = [((c.get(k) or {}).get("precio"), f"{n}") for k, n in (("nivel_clave", "nivel clave"), ("soporte", "soporte"))]
        if h1.get("max"):
            up.append((h1["max"][1], "cuantil 50 % del máximo 1h"))
        if h1.get("min"):
            dn.append((h1["min"][1], "cuantil 50 % del mínimo 1h"))
        plan = az.analizar(float(self.price), self.direction, self.orderflow, self.micro, self._atr5(now),
                           2 * (self.cfg.fee_bps + self.cfg.slippage_bps), up, dn, self.auto_size,
                           (lambda tp1, st: self._prob_rango(now, tp1, st)), now, self._fb_pesos(),
                           sigma_fn=lambda h: self._sigma_pp(now, h), velas=self._velas_cerradas(now),
                           posicion=self._posicion_abierta(), cambio=self.__dict__.get("_cambio"))
        if plan.get("disponible"):
            plan["recorrido"] = sem
            if sem and sem.get("color") == "rojo":
                plan["vale"] = "no"
                plan["vale_motivo"] = "mercado lento"
                plan.setdefault("advertencias", []).append("Mercado lento: en 15 min el precio suele moverse menos de lo que cuestan las comisiones.")
        return plan

    def _adoptar(self, plan: dict, now: int) -> None:
        """Fija el plan: lo persiste para medir su resultado y empieza su seguimiento."""
        plan["id"] = now
        try:
            fb.plan_guardar(self.store.db, plan)        # persiste el plan (sobrevive reinicios) para medir su resultado
            fb.ensure(self.store.db)
            fb.prob_plan_registrar(self.store.db, plan)  # prob_tp1 mostrada -> calibración en vivo
        except Exception:  # noqa: BLE001
            logging.getLogger("btcintel.engine").exception("no se pudo guardar el plan")
        plan["asistente"] = {"accion": self.decision.get("accion"), "fase": self.decision.get("fase")}
        az.seguir(plan, float(self.price), self._close5(now, now), now)
        plan["mantenido"] = False
        self.plan_boton = plan

    def _auto_tick(self, now: int) -> None:
        """Regla P_seg (autoplan.py): en cada cierre 5m decide SOLO si muestra un plan nuevo; nunca reemplaza uno vigente."""
        b5 = now // 300_000
        if b5 == self.__dict__.get("_auto_b5") or self.price != self.price:
            return
        self._auto_b5 = b5
        est = self.__dict__.setdefault("_auto_est", ap.estado_nuevo())
        pb = self.plan_boton
        if pb and pb.get("disponible") and not pb.get("no_entres") and pb.get("modo") != "posicion":
            if pb.get("vigente", True):
                self.auto = {"t": now, "mostrar": True, "motivo": "Plan vigente: no se cambia hasta que gane, toque el stop, se invalide o caduque.",
                             "ve_neto_pct": None, "estado": "vigente"}
                return
            ap.registrar_fin(est, pb, float(self.price), now)
        if self._posicion_abierta():
            self.auto = {"t": now, "mostrar": False, "motivo": "Tienes una posición abierta: pulsa Analizar para la guía de tu posición.",
                         "ve_neto_pct": None, "estado": "posicion"}
            return
        from . import primer_paso as pp
        try:
            plan = self._calc_plan(now)
        except Exception:  # noqa: BLE001
            logging.getLogger("btcintel.engine").exception("autoplan: no se pudo calcular el plan")
            return
        d = ap.decidir(est, plan, float(self.price), self._sigma_pp(now, ap.HORIZ_MIN), now,
                       lambda x, tp, st, lado, sg, h: pp.prob_tp_antes_stop(x, tp, st, lado, sg, ap.HORIZ_MIN, hora_utc=h).get("prob"))
        if d["mostrar"]:
            plan["auto"] = True
            self._adoptar(plan, now)
        self.auto = {"t": now, **d, "estado": "nuevo" if d["mostrar"] else "no_entres",
                     "racha": est["racha"], "r_dia": est["r_dia"], "pausa_hasta": est["pausa_hasta"]}

    def _fb_pesos(self):
        try:
            return fb.pesos_vigentes(self.store.db)
        except Exception:  # noqa: BLE001
            return None

    def _fb_tick(self, now: int) -> None:
        """Aprendizaje: guarda proyecciones de rango mostradas, resuelve rangos y planes vencidos con velas 1m reales."""
        if self.cfg.mode == "sim":
            return
        db = self.store.db
        if not getattr(self, "_fb_ok", False):
            fb.ensure(db)
            self._fb_ok = True
        fb.rango_registrar(db, now, self._rango[1], self._fb_fact)
        fb.sem_registrar(db, now, self._sem[1])
        if now - getattr(self, "_fb_res_t", 0) >= 30_000:
            self._fb_res_t = now
            a1 = self.series[60_000].arrays()
            fb.rango_resolver(db, a1, now)
            fb.plan_resolver(db, a1, now)
            fb.prob_resolver(db, a1, now)
            self._fb_fact = fb.rango_factores(db)

    def aprendizaje(self) -> dict:
        if not getattr(self, "_fb_ok", False):
            fb.ensure(self.store.db)
            self._fb_ok = True
        return fb.aprendizaje(self.store.db)

    def _plan_track(self, now: int) -> None:
        if self.plan_boton and self.plan_boton.get("disponible"):
            az.seguir(self.plan_boton, float(self.price), self._close5(now, int(self.plan_boton.get("t") or now)), now)

    def _track_decision(self, now: int) -> None:
        """Registra la decisión vigente y resuelve las abiertas con velas (track record)."""
        from . import journal as jn
        db = self.store.db
        jn.dec_record(db, self.decision)
        if now - getattr(self, "_dec_res_t", 0) >= 30_000:
            self._dec_res_t = now
            jn.dec_resolve(db, self.series[60_000].arrays(), self.series[900_000].arrays(), now)

    def evaluate_predictions(self, now: int | None = None) -> int:
        """Marca el resultado de predicciones operables abiertas con las velas guardadas (1m si cubren la hora; si no, 15m)."""
        now = now or now_ms()
        db = self.store.db
        rows = db.execute("SELECT id, t, dir, tipo, trigger, entry, stop, tp1, tp2 FROM predictions "
                          "WHERE operable=1 AND status IN ('pendiente','abierta')").fetchall()
        if not rows:
            return 0
        a1, a15 = self.series[60_000].arrays(), self.series[900_000].arrays()
        n = 0
        for rid, t, d, tipo, trig, entry, stop, tp1, tp2 in rows:
            a = a1 if len(a1["t"]) and a1["t"][0] <= t else a15
            r = stp.evaluate_row({"t": t, "dir": d, "tipo": tipo, "trigger": trig, "stop": stop, "tp1": tp1, "tp2": tp2}, a, now)
            db.execute("UPDATE predictions SET status=?, result=?, entry_t=?, tp1_t=?, result_t=? WHERE id=?",
                       (r["status"], r["result"], r["entry_t"], r["tp1_t"], r["result_t"], rid))
            n += 1
        db.commit()
        return n

    def predictions_stats(self, now: int | None = None) -> dict:
        self.evaluate_predictions(now)
        rows = [{"scenario": s, "result": r, "status": st} for s, r, st in self.store.db.execute(
            "SELECT scenario, result, status FROM predictions WHERE operable=1")]
        return stp.stats(rows)

    def advice_ctx(self) -> dict:
        """Niveles clave e imán de liquidaciones estimado (si ya se calcularon) para el objetivo final del asistente."""
        return {"niveles": (self._ctx_levels or {}).get("levels", []), "liq": getattr(self, "_ctx_mag", None)}

    # ---------- contexto informativo (niveles, liquidaciones estimadas, estructura); no afecta recomendaciones ni score ----------
    def _context_tick(self, now: int) -> None:
        """Cálculos caros con caché: niveles cada 60 s, mapa de liquidaciones cada 30 s, estructura al cerrar vela 5m."""
        c, T = self.ctx, self._ctx_t
        px = self.price
        if now - T["niveles"] >= 60_000:
            T["niveles"] = now
            kl = lv.key_levels(self.series[60_000].arrays(), now)
            self._ctx_levels = kl
            near = [x for x in kl["levels"] if abs(x["price"] / px - 1) <= 0.03]
            top = sorted(near, key=lambda x: -x["strength"])[:12]
            c["niveles"] = [{"price": round(x["price"], 1), "kind": x["kind"], "label": x["label"], "strength": x["strength"],
                             "dist_pct": round((x["price"] / px - 1) * 100, 3)} for x in sorted(top, key=lambda x: x["price"])]
            c["sesion"], c["next_funding_min"] = kl["session"], kl["next_funding_min"]
        self._nivel_clave_tick(now, px)
        if now - T["liq"] >= 30_000:
            T["liq"] = now
            m = lm.estimate_map(list(self.oi), list(self.ctx_trades), list(self.liqs), price=px, now=now)
            mg = lm.magnets(m, px, n=2)
            self.liq_map = m
            if now - self._liq_snap_t >= 60_000:
                self._liq_snap_t = now
                self.liq_hist.append(tl.rebin(m))
            self._ctx_mag = mg
            cut = now - 600_000
            ice = lm.icebergs([x for x in self.ctx_trades if x[0] >= cut], self.book, now=now) if self.book.synced else []
            c["liquidaciones_estimadas"] = {
                "estimado": True, "up": mg["up"], "down": mg["down"],
                "mapa": [{"price": b["price"], "long_usd": round(b["long_usd"]), "short_usd": round(b["short_usd"])}
                         for b in self._map_bins(m, px)]}
            c["icebergs"] = [{**e, "price": round(e["price"], 1)} for e in ice[:5]]
        s5 = self.series[300_000].bars
        key = s5[-1].t if s5 else None
        if key is not None and key != self._ctx_struct_bar:
            self._ctx_struct_bar = key
            by = {tf: {k: v[:-1] for k, v in self.series[ms].arrays().items()} for tf, ms in (("5m", 300_000), ("15m", 900_000), ("1h", 3_600_000))}
            m = stc.mtf(by)
            c["estructura"] = {"direccion": m["direccion"], "alineadas": m["alineadas"], "acuerdo": m["acuerdo"],
                               "por_tf": {tf: {"trend": r["trend"], "last_event": r["last_event"] and {k: r["last_event"][k] for k in ("tipo", "dir")}}
                                          for tf, r in m["por_tf"].items()}}
        if now - T["rec"] >= 60_000 and self._ctx_levels and px == px:
            T["rec"] = now
            self._record_ctx(now)

    def _nivel_clave_tick(self, now: int, px: float) -> None:
        """snapshot.contexto.nivel_clave: lv.NivelClaveTracker recalcula solo al cerrar cada vela de 5m, con histéresis
        (se mantiene hasta ruptura con cierre 5m, rival +30 % o 60 min sin tocarlo); entre cierres solo distancia/cerca."""
        tr = self.__dict__.get("_nk_tr")
        if tr is None:
            tr = self._nk_tr = lv.NivelClaveTracker()
        t = None
        if self._ctx_levels and px == px:
            of = self.orderflow or {}
            t = tr.update(self._ctx_levels["levels"], px, now, lambda: self.series[60_000].arrays(), list(self.liqs)[-100:],
                          self._ctx_mag, of.get("absorcion"), of.get("oi_delta"))
            self._nk = tr.out
        if t is not None:
            self.ctx["nivel_clave"] = t["nivel_clave"]
            self.ctx["soporte"], self.ctx["resistencia"] = t["soporte"], t["resistencia"]

    @staticmethod
    def _map_bins(m: dict, px: float, n: int = 24) -> list[dict]:
        """Mapa para mostrar: bins agrupados en `n` franjas dentro de ±3 % del precio."""
        out: dict[int, dict] = {}
        w = px * 0.06 / n
        for b in m["bins"]:
            if abs(b["price"] / px - 1) > 0.03:
                continue
            k = int((b["price"] - px * 0.97) // w)
            o = out.setdefault(k, {"price": round(px * 0.97 + (k + 0.5) * w, 1), "long_usd": 0.0, "short_usd": 0.0})
            o["long_usd"] += b["long_usd"]
            o["short_usd"] += b["short_usd"]
        return [out[k] for k in sorted(out)]

    def _record_ctx(self, now: int) -> None:
        """Cifras numéricas para `learn --from-db` (tabla ctx). Solo se graban las disponibles."""
        px, vals = self.price, {}
        lvls = self._ctx_levels["levels"]
        for key, kind, lab in (("c_poc_dia_pct", "poc", "POC día"), ("c_vwap_dia_pct", "vwap", "VWAP día")):
            x = next((x for x in lvls if x["kind"] == kind and x["label"] == lab), None)
            if x:
                vals[key] = (x["price"] / px - 1) * 100
        for key, side in (("c_nivel_up_pct", "up"), ("c_nivel_dn_pct", "down")):
            x = lv.nearest(lvls, px, side, min_strength=0.5)
            if x:
                vals[key] = (x["price"] / px - 1) * 100
        for side, k in (("up", "arriba"), ("down", "abajo")):
            mg = (self._ctx_mag or {}).get(side) or []
            if mg:
                vals[f"c_liq_{k}_pct"], vals[f"c_liq_{k}_usd"] = mg[0]["dist_pct"], mg[0]["usd"]
        for tf, r in ((self.ctx.get("estructura") or {}).get("por_tf") or {}).items():
            vals[f"c_est_{tf}"] = {"alcista": 1, "bajista": -1}.get(r["trend"], 0)
        for k, v in vals.items():
            self.store.add_ctx(now, k, round(float(v), 4))

    def data_health(self, now: int) -> tuple[bool, str]:
        """Datos aptos para operar: operaciones frescas (< 10 s) y libro sincronizado."""
        mkt = [f for n, f in self.feeds.items() if n.endswith("mercado")]
        if not mkt or not any(f.connected and f.last_ms and now - f.last_ms < 10_000 for f in mkt):
            return False, "operaciones sin actualizar"
        if not self.book.synced:
            return False, "libro de órdenes sincronizando"
        return True, ""

    def _advice_alert(self, adv: dict) -> None:
        d = 0 if adv["action"] == "SALIR" else (1 if adv["action"] == "LONG" else -1)
        plan = adv.get("plan") or {}
        txt = adv["reason"]
        if plan:
            txt += f" Entrada {plan['entry']:,.0f} · Stop {plan['stop']:,.0f} · Objetivos {plan['tp1']:,.0f} / {plan['tp2']:,.0f}."
        self.alerts.fire({"type": "asistente", "horizon": "15m", "dir": d, "intensity": (adv.get("confidence") or {}).get("score", 0),
                          "title": f"Asistente: {adv['headline']}", "text": txt}, adv["t"], adv["price"], self.signals, {})

    def _price_at(self, t: int) -> float | None:
        if not self.price_hist or self.price_hist[0][0] > t:
            return None
        ts = [x[0] for x in self.price_hist]
        k = bisect.bisect_right(ts, t) - 1
        return self.price_hist[k][1] if k >= 0 else None

    def _record(self, now: int) -> None:
        if self.book.synced and (now - self.last_book_rec) >= self.cfg.record_book_every_s * 1000:
            b, a = self.book.top(self.cfg.record_book_levels)
            if self.cfg.record_book_raw:
                self.store.add_book(now, self.cfg.book_market, self.book.mid(), b, a)
            self.last_book_rec = now
        if self.cfg.book_bins and self.book.synced and (now - self.last_bins_rec) >= self.cfg.record_book_every_s * 1000:
            mid, bb, ba = self.book.bins()
            self.store.add_bins(now, self.cfg.book_market, mid, BIN_FRAC, bb, ba)
            self.last_bins_rec = now
        for h, s in self.signals.items():
            every = max(5_000, HORIZONS[h] // 6)
            if s["phase"] != "calentando" and now - self.last_sig_rec.get(h, 0) >= every:
                ev = [e["key"] + ("+" if e["dir"] > 0 else "-" if e["dir"] < 0 else "0") for e in s["pro"] + s["contra"] + s["context"]]
                self.store.add("signals", (now, h, s["bias"], s["score"], s["intensity"], s["phase"], s["price"],
                                           s["stop"], s["invalidation"], ",".join(ev)))
                self.last_sig_rec[h] = now

    # ---------- vistas para la interfaz ----------
    def pressure(self, now: int, window_ms: int) -> dict:
        buy = sell = 0.0
        for t, usd, s in reversed(self.recent_trades):
            if now - t > window_ms:
                break
            if s:
                sell += usd
            else:
                buy += usd
        tot = buy + sell
        return {"buy_usd": round(buy), "sell_usd": round(sell), "ratio": round(buy / tot, 3) if tot else 0.5}

    def heat_column(self, nbins: int = 120) -> dict | None:
        """Columna del mapa de liquidez: volumen en reposo por intervalo de precio alrededor del mid."""
        if not self.book.synced:
            return None
        mid = self.book.mid()
        if not self.heat_step:  # rejilla FIJA de precios (se fija al arrancar): las columnas se alinean en el tiempo
            self.heat_step = max(1.0, float(round(mid * 0.0001)))   # ~0.01 % (≈ $10 a $100k)
        step = self.heat_step
        center = round(mid / step) * step
        b, a = self.book.binned(center, step, nbins)
        return {"lo": center - step * nbins / 2, "step": step, "bids": [round(x, 3) for x in b], "asks": [round(x, 3) for x in a]}

    def volatility(self) -> dict:
        out = {}
        if self.volmodel and self.volmodel.get("usar") and self.cfg.mode != "sim":
            from .volmodel import forecast
            a1 = self.series[60_000].arrays(last=3000)
            exp = {h: forecast(a1, self.volmodel, h) for h in ("5m", "15m", "1h")}
            out["esperada"] = {h: v for h, v in exp.items() if v}
        for name, tf in (("1m", 60_000), ("15m", 900_000)):
            arr = self.series[tf].arrays(last=400)
            if len(arr["c"]) < 40:
                continue
            f = compute(arr)
            from .indicators import pct_rank
            lr = np.diff(np.log(arr["c"][-61:]))
            per_year = 365 * 24 * 3600 * 1000 / tf
            out[name] = {"atr": round(float(f.atr[-1]), 2), "atr_pct": round(float(f.atr[-1] / arr["c"][-1] * 100), 4),
                         "rv_annual_pct": round(float(np.std(lr) * np.sqrt(per_year) * 100), 1),
                         "bbw_pctile": round(pct_rank(f.bbw, len(f) - 1, 300), 3)}
        return out

    def recargar_modelos(self) -> None:
        """Tras un reemplazo de autotrain: vuelve a leer data/rangecast.json y data/semaforo.json (data/ manda sobre validated/)."""
        self._sem_cfg, self._sem, self._rango = None, (0, None), (0, None)
        from . import primer_paso as pp
        from .modelos import elegir
        pp._CACHE.clear()
        try:
            self.rangecast = elegir("rango")[0]
        except Exception:  # noqa: BLE001
            pass

    def automejora_vista(self) -> dict | None:
        try:
            return self.automejora.vista() if self.automejora else {"estado": "apagado", "ultimo": None, "proximo": None, "modelos": {}}
        except Exception:  # noqa: BLE001 — nunca tumba el snapshot
            return None

    def semaforo(self, now: int) -> dict | None:
        """snapshot["semaforo"]: ¿hay recorrido a 15 min para cubrir comisiones? (btcintel/semaforo.py). None en sim o sin modelo."""
        if self.cfg.mode == "sim":
            return None
        if now - self._sem[0] < 10_000:
            return self._sem[1]
        out = None
        try:
            from . import semaforo as sm
            if self._sem_cfg is None:
                self._sem_cfg = sm.cargar() or {}
            out = sm.calcular(self.series[60_000].arrays(last=1500), self._sem_cfg, self.cfg.symbol, now)
        except Exception:                      # nunca tumba el snapshot
            out = None
        self._sem = (now, out)
        return out

    def rango(self, now: int) -> dict | None:
        """snapshot["rango"]: cuantiles de max/min y prob. calibrada de tocar nivel clave/soporte/resistencia. None sin flag válido."""
        if not self.rangecast or self.cfg.mode == "sim" or not self.price or self.price != self.price:
            return None
        if now - self._rango[0] < 15_000:
            return self._rango[1]
        out = None
        try:
            from .rangecast import forecast
            c = self.ctx
            lv = {n: (c.get(k) or {}).get("precio") for n, k in (("nivel_clave", "nivel_clave"), ("soporte", "soporte"), ("resistencia", "resistencia"))}
            out = forecast(self.series[60_000].arrays(last=3000), self.rangecast, self.cfg.symbol, float(self.price), lv, self._fb_fact)
        except Exception:                      # nunca tumba el snapshot
            out = None
        self._rango = (now, out)
        return out

    def _aprend_cache(self, now: int) -> dict | None:
        if now - getattr(self, "_apr_t", 0) < 15_000:
            return getattr(self, "_apr", None)
        try:
            self._apr = self.aprendizaje()
            if self.automejora is not None:           # calibración en vivo rota => adelanta el reentreno (mismo gate, máx. 1/24 h)
                from .modelos import pedir_desde_aprendizaje
                pedir_desde_aprendizaje(self._apr)
        except Exception:  # noqa: BLE001 — nunca tumba el snapshot
            self._apr = None
        self._apr_t = now
        return self._apr

    def snapshot(self, now: int) -> dict:
        b, a = self.book.top(25) if self.book.synced else ([], [])
        return {
            "t": now, "mode": self.cfg.mode, "symbol": self.cfg.symbol, "price": self.price,
            "feeds": [f.as_dict(now) for f in self.feeds.values()],
            "book": {"synced": self.book.synced, "bids": b, "asks": a, "market": self.cfg.book_market,
                     "imb_01": round(self.book.imbalance(0.001), 3) if self.book.synced else None,
                     "imb_05": round(self.book.imbalance(0.005), 3) if self.book.synced else None},
            "walls": [{"side": w.side, "price": w.price, "usd": round(w.price * w.qty), "age_s": round((now - w.first_ms) / 1000)}
                      for w in self.liq_tracker.walls.values()],
            "liq_events": self.liq_tracker.events[-15:],
            "heat": self.heat_column(),
            "pressure": {"30s": self.pressure(now, 30_000), "5m": self.pressure(now, 300_000)},
            "big_trades": list(self.big_trades)[-30:], "big_threshold_usd": round(self.big_threshold()),
            "liquidations": list(self.liqs)[-30:],
            "oi": self.oi[-1][1] if self.oi else None, "funding": self.funding,
            "extras": {**self.x.view(now), "salud": self.extras_health(now)},
            "direccion": self.direction, "signals": self.signals, "volatility": self.volatility(), "advice": self.advice,
            "decision": self.decision, "analisis": self.plan_boton, "auto": self.__dict__.get("auto"), "orderflow": self.orderflow, "micro": self.micro,
            "account": self.account_view(), "contexto": self.ctx, "rango": self.rango(now), "semaforo": self.semaforo(now), "aprendizaje": self._aprend_cache(now), "automejora": self.automejora_vista(), "tendencia_linea": self.__dict__.get("_tl"), "cambio": self.__dict__.get("_cambio") or [],
            "paper": paper_stats(self.store.paper_rows(500)) if self.cfg.paper_enabled else None,
        }

    def _position_alerts(self, now: int) -> None:
        """Avisa (página/Telegram) si TU posición real está en peligro. Máximo 1 aviso por tipo cada 10 min."""
        a = self.account_view() or {}
        g = a.get("guidance")
        if not g:
            return
        for kind, msg in g["messages"]:
            if kind not in ("peligro", "riesgo"):
                continue
            if msg.startswith("El mercado ya no te favorece") and g.get("has_stop"):
                continue                       # con stop puesto no hace falta un aviso flotante
            key = "pos:" + kind + ":" + "".join(ch for ch in msg[:30] if not (ch.isdigit() or ch in ".,%"))
            if self.alerts._cool(key, now, 600_000):
                self.alerts.fire({"type": "asistente", "horizon": "pos", "dir": 0, "intensity": 100 if kind == "peligro" else 60,
                                  "title": "Tu posición: " + ("⚠ PELIGRO" if kind == "peligro" else "atención"), "text": msg},
                                 now, self.price, self.signals, {})

    def account_view(self) -> dict | None:
        if self.account is None:
            return {"configured": False}
        if getattr(self.account, "rejected", False):
            return {**self.account.public(), "configured": True}
        if not self.account.configured:
            return {"configured": False}
        a = self.account.public()
        if a.get("status") == "ok" and self.signals and self.price == self.price:
            for p in a.get("positions", []):
                if p["symbol"] == self.cfg.symbol:
                    a["guidance"] = position_guidance(p, self.price, self.signals, a.get("open_orders", []))
        if a.get("status") == "ok":
            pos = next((p for p in a.get("positions", []) if p["symbol"] == self.cfg.symbol), None)
            a["lines"] = position_lines(pos, a.get("open_orders", []))
        return a

    def _steady_bias(self, now: int, sigs: dict) -> None:
        """Histéresis del sesgo por horizonte: el score se recalcula cada segundo con la vela abierta y puede rozar el
        umbral; el sesgo mostrado solo cambia si el score lo cruza con margen y se sostiene (más tiempo en horizontes largos)."""
        for h, sg in sigs.items():
            if sg.get("phase") == "calentando" or sg.get("modelo") == "aprendido":
                continue
            prev = self._bias_state.get(h)            # (sesgo, candidato, desde)
            sc, want = sg["score"], sg["bias"]
            if prev is None:
                self._bias_state[h] = (want, None, now)
                continue
            cur = prev[0]
            enter, leave = 0.15, 0.10
            if cur == "alcista":
                want = "bajista" if sc < -(enter + 0.05) else "alcista" if sc > leave else "neutral"
            elif cur == "bajista":
                want = "alcista" if sc > enter + 0.05 else "bajista" if sc < -leave else "neutral"
            hold = min(60_000, max(5_000, HORIZONS.get(h, 60_000) // 60))   # 30s/1m/5m→5s, 15m→15s, 1h→60s
            if want == cur:
                self._bias_state[h] = (cur, None, now)
            else:
                cand, since = (want, now) if prev[1] != want else (prev[1], prev[2])
                if now - since >= hold:
                    cur, cand = want, None
                self._bias_state[h] = (cur, cand, since)
            if sg["bias"] != cur:
                sg["bias"] = cur
                if cur == "neutral":
                    sg["phase"] = "neutral"

    def _detect_position_changes(self, now: int) -> None:
        """Detecta cuando ABRES, CIERRAS o cambias el stop de tu operación de futuros y te avisa (una vez por cambio)."""
        a = self.account_view() or {}
        if a.get("status") != "ok":
            return
        pos = next((p for p in a.get("positions", []) if p["symbol"] == self.cfg.symbol), None)
        stops = sorted(round(x["price"], 1) for x in a.get("lines", []) if x["kind"] == "stop")
        cur = (1 if pos["amt"] > 0 else -1, round(pos["entry"], 1)) if pos else None
        prev = self._pos_state
        self._pos_state = (cur, stops)
        if prev is None:                      # primera lectura tras arrancar: solo memoriza
            return
        pcur, pstops = prev
        msg = None
        if cur and not pcur:
            side = "LONG (compra)" if cur[0] > 0 else "SHORT (venta)"
            msg = (f"Detecté tu nueva operación {side} en {cur[1]:,.1f}. "
                   + (f"Stop en {stops[0]:,.1f}." if stops else "⚠ No tiene stop loss: colócalo ya."))
        elif pcur and not cur:
            msg = "Tu operación de futuros se cerró."
        elif cur and pcur and cur[0] != pcur[0]:
            msg = f"Tu posición cambió de sentido: ahora {'LONG' if cur[0] > 0 else 'SHORT'} en {cur[1]:,.1f}."
        elif cur and stops != pstops:
            msg = (f"Tu stop ahora está en {', '.join(f'{x:,.1f}' for x in stops)}." if stops
                   else "⚠ Quitaste tu stop loss: tu operación quedó sin protección.")
        if msg:
            self.alerts.fire({"type": "asistente", "horizon": "pos", "dir": cur[0] if cur else 0, "intensity": 70,
                              "title": "Tu operación", "text": msg}, now, self.price, self.signals, {})

    def plan(self, margin: float, leverage: float, side: str) -> dict:
        """Plan para el monto y apalancamiento del usuario. side: auto (asistente) | long | short."""
        if self.price != self.price or not self.signals:
            return {"ok": False, "msg": "Aún no hay datos del mercado."}
        adv = self.advice or {}
        if side == "auto":
            if adv.get("state") in ("nueva", "activa") and adv.get("plan"):   # VIGILAR no es una orden de entrada
                d = adv["plan"]["side"]
            else:
                return {"ok": False, "waiting": True,
                        "msg": "Esperando señal: el asistente aún no recomienda entrar. Elige LONG o SHORT para calcular "
                               "el stop de una operación tuya."}
        else:
            d = 1 if side == "long" else -1
        sty = self.advisor.sty
        sa, sb = (self.signals.get(h) for h in sty["stop_hz"][:2])   # señal del estilo y su respaldo
        p = adv.get("plan") if side == "auto" else None
        if p and adv.get("state") == "activa":
            entry, stop, tp1, tp2 = p["entry"], p["stop"], p["tp1"], p["tp2"]
            why = "stop del plan del asistente"
        else:
            entry = self.price
            stop, why = technical_stop(entry, d, sa, sb, atr_min=sty["min_atr"],
                                       min_dist=self.advisor._min_risk(entry, (sa or sb or {}).get("atr") or 0))
            if stop is None:
                return {"ok": False, "msg": why}
            t = self.advisor.targets(entry, d, abs(entry - stop), sa, self.advice_ctx())
            tp1, tp2 = round(t["tp1"], 1), round(t["tp2"], 1)
        acc = self.account_view() or {}
        avail = acc.get("available") if acc.get("status") == "ok" else None
        ev = evaluate(margin, leverage, d, entry, stop, tp1, tp2, self.cfg.fee_bps, self.cfg.slippage_bps, available=avail)
        against = (d > 0 and adv.get("action") == "SHORT") or (d < 0 and adv.get("action") == "LONG")
        if against:
            ev["warnings"].insert(0, "El asistente recomienda la dirección CONTRARIA en este momento.")
            ev["level"] = "peligro"
        elif side != "auto" and adv.get("action") in ("ESPERAR", "VIGILAR"):
            ev["warnings"].insert(0, "El asistente no ve una oportunidad clara ahora: si entras, es bajo tu criterio.")
            if ev["level"] == "ok":
                ev["level"] = "riesgo"
        return {"ok": True, **ev, "stop_reason": why}

    def chart(self, tf_name: str, limit: int = 500) -> list[dict]:
        s = self.series[CHART_TFS[tf_name]]
        return [b.as_dict() for b in list(s.bars)[-limit:]]
