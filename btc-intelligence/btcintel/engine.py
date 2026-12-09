"""Motor central: recibe eventos de los alimentadores, mantiene el estado y calcula señales 1 vez por segundo.

Todo el procesamiento continuo es matemático (numpy); no se usa IA generativa en el camino de datos.
"""
from __future__ import annotations

import bisect
import math
import time
from collections import deque

import json

import numpy as np

from . import market as mk
from .advisor import Advisor
from .risk import evaluate, position_guidance, position_lines, targets, technical_stop
from .alerts import AlertManager, paper_stats
from .bars import Bar, BarSeries
from .book import BIN_FRAC, LiquidityTracker, OrderBook
from .config import HORIZONS, ROOT, Settings
from . import extras as ex
from .features import compute
from .learn import load_learned
from .regime import load_weights as load_regime_weights
from .signals import HORIZON_TF, MICRO_W, build_signal, load_calibration
from .storage import Store

CHART_TFS = {"5s": 5_000, "15s": 15_000, "1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000}
TF_NAME = {v: k for k, v in CHART_TFS.items()}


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
        self._last_funding_record_ms: int | None = None
        self.price = float("nan")
        self.price_hist: deque[tuple[int, float]] = deque(maxlen=8000)  # (t, precio) cada segundo, ~2.2 h
        self.sweep: dict | None = None
        self.heat_step = 0.0
        self.recent_trades: deque[tuple[int, float, bool]] = deque(maxlen=20000)  # (t, usd, sell)
        self.feeds: dict[str, FeedStatus] = {}
        self.signals: dict[str, dict] = {}
        self.heat_col: dict = {}
        self.alerts = AlertManager(cfg, self.store)
        self.advisor = Advisor(cfg, self.store)
        self.account = None   # se asigna en el arranque (BinanceAccount o SimAccount)
        self._pos_state = None
        self._bias_state: dict = {}  # (lado, entrada), stops: para detectar cuándo abres/cierras tu operación
        self.advice: dict = {}
        self.advisor.listeners.append(self._advice_alert)
        self.cal = load_calibration(cfg.calibration_path)
        self.regime_w = load_regime_weights(ROOT / "data" / "regime_weights.json")   # identidad si no validado
        self.learned = load_learned()
        try:                                   # volatilidad esperada: solo si data/volmodel.json está validado (usar=true)
            self.volmodel = json.loads((ROOT / "data" / "volmodel.json").read_text())
        except (OSError, ValueError):
            self.volmodel = None          # data/weights.json; build_signal lo usa solo si validado y fuente real
        self.x = ex.ExtraState()               # contexto adicional (extras.py); vacío si los feeds están apagados
        self.last_book_rec = 0
        self.last_bins_rec = 0
        self.last_sig_rec: dict[str, int] = {}
        self.started_ms = now_ms()

    def feed(self, name: str) -> FeedStatus:
        if name not in self.feeds:
            self.feeds[name] = FeedStatus(name)
        return self.feeds[name]

    # ---------- entrada de eventos ----------
    def on_trade(self, ts: int, price: float, qty: float, buyer_is_maker: bool, mkt: str = "fut") -> None:
        self.price = price
        for s in self.series.values():
            s.add_trade(ts, price, qty, buyer_is_maker)
        usd = price * qty
        self.recent_trades.append((ts, usd, buyer_is_maker))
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

    def big_threshold(self) -> float:
        if len(self.sizes) < 500:
            return max(self.cfg.big_trade_min_usd, 1e6)
        return max(self.cfg.big_trade_min_usd, float(np.percentile(self.sizes, 99.5)))

    def on_liquidation(self, ts: int, side: str, price: float, qty: float, venue: str = "binance") -> None:
        """side = lado de la orden forzada: SELL = largo liquidado (presión bajista)."""
        x = {"t": ts, "side": side, "price": price, "qty": qty, "usd": price * qty, "venue": venue}
        self.liqs.append(x)
        self.store.add("liquidations", (ts, side, price, qty, x["usd"], venue))

    def on_oi(self, ts: int, oi: float) -> None:
        self.oi.append((ts, oi))
        self.store.add("oi", (ts, oi))

    def on_mark(self, ts: int, mark: float, idx: float, rate: float, next_t: int) -> None:
        prev = self.funding.get("t")
        if prev is not None and ts < prev:
            return
        self.funding = {"t": ts, "mark": mark, "index": idx, "rate": rate, "next_t": next_t}
        if self._last_funding_record_ms is None or ts - self._last_funding_record_ms >= 60_000:
            self.store.add("funding", (ts, mark, idx, rate, next_t))
            self._last_funding_record_ms = ts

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
        self.advice = self.advisor.update(now, self.price, sigs, ok, note)
        self._position_alerts(now)
        self._detect_position_changes(now)
        self.alerts.track(now, self.price)
        if time.time() - self.store.last_flush >= 2:
            self.store.flush()
        return self.snapshot(now)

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
            "signals": self.signals, "volatility": self.volatility(), "advice": self.advice,
            "account": self.account_view(),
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
        now = now_ms()
        if not self.recent_trades or not 0 <= now - self.recent_trades[-1][0] < 10_000:
            return {"ok": False, "msg": "El precio negociado está desactualizado. Espera a que lleguen operaciones recientes."}
        adv = self.advice or {}
        if side == "auto":
            if adv.get("action") in ("LONG", "SHORT", "VIGILAR") and adv.get("plan"):
                d = adv["plan"]["side"]
            else:
                return {"ok": False, "msg": "El asistente no recomienda entrar ahora. Elige LONG o SHORT para calcular "
                                            "el stop de una operación tuya."}
        else:
            d = 1 if side == "long" else -1
        s15, s5 = self.signals.get("15m"), self.signals.get("5m")
        p = adv.get("plan") if side == "auto" else None
        if p and adv.get("state") == "activa":
            entry, stop, tp1, tp2 = p["entry"], p["stop"], p["tp1"], p["tp2"]
            why = "stop del plan del asistente"
        else:
            entry = self.price
            stop, why = technical_stop(entry, d, s15, s5)
            if stop is None:
                return {"ok": False, "msg": why}
            tp1, tp2 = targets(entry, d, stop, s15)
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
        ev["warnings"].append(f"Punto de equilibrio estimado: {ev['breakeven']:,.1f} USDT por BTC, con comisión y deslizamiento.")
        if ev["rr1_net"] is not None:
            ev["warnings"].append(f"Beneficio/riesgo neto estimado: objetivo 1 {ev['rr1_net']:.2f} a 1 · "
                                  f"objetivo 2 {ev['rr2_net']:.2f} a 1.")
        elif stop == entry:
            ev["warnings"].append("Con el stop en la entrada, la pérdida estimada corresponde a comisión y deslizamiento.")
        elif ev["stop_net_usdt"] > 0:
            ev["warnings"].append("Si la salida se ejecuta al nivel del stop, el resultado neto estimado es positivo.")
        funding = self._plan_funding(now, margin * ev["leverage"] / entry, d)
        if funding is not None:
            rate = funding["rate"]
            if rate == 0:
                effect = "impacto estimado de 0 % del nocional"
            else:
                direction = "pagarías" if rate * d > 0 else "recibirías"
                effect = f"{direction} {abs(rate):.4%} del nocional al precio de marca"
            ev["warnings"].append(f"Funding en unos {funding['minutes']} min: {effect} si mantienes la posición y la tasa sigue igual. "
                                  "Se calcula aparte del neto.")
        return {"ok": True, **ev, "stop_reason": why, "funding_estimate": funding}

    def _plan_funding(self, now: int, qty: float, side: int) -> dict | None:
        funding = self.funding
        if (self.cfg.mode == "sim" or not funding or not 0 <= now - funding["t"] < 10_000
                or funding["next_t"] <= now or not math.isfinite(funding["rate"])
                or not 0 < funding["mark"] < math.inf):
            return None
        return {"next_t": funding["next_t"], "minutes": math.ceil((funding["next_t"] - now) / 60_000),
                "rate": funding["rate"], "cash_flow_usdt": round(-side * qty * funding["mark"] * funding["rate"], 2)}

    def chart(self, tf_name: str, limit: int = 500) -> list[dict]:
        s = self.series[CHART_TFS[tf_name]]
        return [b.as_dict() for b in list(s.bars)[-limit:]]
