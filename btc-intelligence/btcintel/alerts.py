"""Alertas con anti-repetición (enfriamiento + histéresis), Telegram opcional, seguimiento del resultado posterior
y paper trading (sin dinero real)."""
from __future__ import annotations

import asyncio
import logging
import time

import httpx

from .config import HORIZONS, Settings
from .storage import Store

log = logging.getLogger("btcintel.alerts")

COOLDOWN_MS = {"30s": 180_000, "1m": 300_000, "5m": 900_000, "15m": 1_800_000, "1h": 5_400_000}
OUTCOME_H = {h: ms for h, ms in HORIZONS.items() if ms <= 3_600_000}  # 4h/1d: solo para el asistente; # se mide el precio a +30s, +1m, +5m, +15m, +1h


class AlertManager:
    def __init__(self, cfg: Settings, store: Store):
        self.cfg, self.store = cfg, store
        self.last_fire: dict[str, int] = {}
        self.armed: dict[str, bool] = {}
        self.pending: list[dict] = []        # alertas esperando su resultado
        self.listeners: list = []            # callbacks (difusión WebSocket)
        self.paper_open: dict[str, dict] = {}
        self._tg = httpx.AsyncClient(timeout=10) if cfg.telegram_token and cfg.telegram_chat else None

    def _cool(self, key: str, now: int, ms: int) -> bool:
        if now - self.last_fire.get(key, -10**15) < ms:
            return False
        self.last_fire[key] = now
        return True

    def evaluate(self, now: int, price: float, signals: dict[str, dict], extras: dict) -> list[dict]:
        fired: list[dict] = []
        thr = self.cfg.alert_min_intensity
        for h, s in signals.items():
            if s["phase"] == "calentando" or h not in COOLDOWN_MS:   # 4h/1d no generan alertas (solo asistente)
                continue
            d = 1 if s["bias"] == "alcista" else -1 if s["bias"] == "bajista" else 0
            key = f"senal:{h}"
            h_thr = thr + (15 if h == "30s" else 0)
            if d == 0 or s["intensity"] < 0.6 * h_thr:
                self.armed[key] = True       # histéresis: se rearma al bajar claramente
            prev_dir = self.armed.get(key + ":dir")
            if d and s["intensity"] >= h_thr and (self.armed.get(key, True) or prev_dir != d):
                if self._cool(f"{key}:{d}", now, COOLDOWN_MS[h]):
                    self.armed[key] = False
                    self.armed[key + ":dir"] = d
                    tipo = "Movimiento en curso" if s["phase"] == "en_curso" else "Señal temprana"
                    fired.append({"type": "senal", "horizon": h, "dir": d, "intensity": s["intensity"],
                                  "title": f"{tipo} {s['bias'].upper()} · {h} · {s['intensity']}/100",
                                  "text": s["explanation"], "stop": s.get("stop")})
            for e in s["pro"] + s["contra"] + s["context"]:
                k = e["key"]
                if k == "cascada_liquidaciones" and self._cool(f"cascada:{e['dir']}", now, 300_000):
                    fired.append({"type": "cascada", "horizon": h, "dir": e["dir"], "intensity": int(e["strength"] * 100),
                                  "title": "Cascada de liquidaciones", "text": e["text"]})
                elif k == "patron_spoofing" and self._cool("spoof", now, 600_000):
                    fired.append({"type": "spoofing", "horizon": h, "dir": 0, "intensity": int(e["strength"] * 100),
                                  "title": "Patrón compatible con spoofing", "text": e["text"]})
                elif k == "volumen_anormal" and h == "1m" and e["strength"] > 0.5 and self._cool("vol", now, 300_000):
                    fired.append({"type": "volumen", "horizon": h, "dir": e["dir"], "intensity": int(e["strength"] * 100),
                                  "title": "Volumen anormal", "text": e["text"]})
                elif k == "compresion_volatilidad" and h == "15m" and self._cool("compresion", now, 7_200_000):
                    fired.append({"type": "compresion", "horizon": h, "dir": 0, "intensity": int(e["strength"] * 100),
                                  "title": "Volatilidad comprimida (15m)", "text": e["text"]})
                elif k == "ruptura" and h in ("5m", "15m") and self._cool(f"ruptura:{h}:{e['dir']}", now, 900_000):
                    fired.append({"type": "ruptura", "horizon": h, "dir": e["dir"], "intensity": int(e["strength"] * 100),
                                  "title": f"Ruptura {'alcista' if e['dir'] > 0 else 'bajista'} ({h})", "text": e["text"]})
        for a in fired:
            self.fire(a, now, price, signals, extras)
        return fired

    def fire(self, a: dict, now: int, price: float, signals: dict, extras: dict) -> None:
        """Registra, notifica (página/Telegram) y empieza a medir el resultado posterior de una alerta."""
        a["t"], a["price"] = now, price
        a["snapshot"] = {"signals": {h: {k: s.get(k) for k in ("bias", "score", "intensity", "phase", "atr", "stop",
                                                                   "invalidation")} for h, s in signals.items()},
                         **extras}
        a["id"] = self.store.insert_alert(a)
        self.pending.append({"id": a["id"], "t": now, "price": price, "dir": a["dir"], "res": {}, "mx": price,
                             "mn": price})
        if self._tg and (a["type"] == "asistente" or not self.cfg.telegram_only_assistant):
            asyncio.get_event_loop().create_task(self._telegram(a))
        if a["type"] == "senal" and self.cfg.paper_enabled:
            self._paper_open(a, signals[a["horizon"]])
        for cb in self.listeners:
            cb(a)

    def track(self, now: int, price: float) -> None:
        """Registra el comportamiento posterior de cada alerta y cierra operaciones simuladas."""
        keep = []
        for p in self.pending:
            p["mx"], p["mn"] = max(p["mx"], price), min(p["mn"], price)
            for h, ms in OUTCOME_H.items():
                if h not in p["res"] and now - p["t"] >= ms:
                    p["res"][h] = round((price / p["price"] - 1) * 1e4, 2)   # bps
            if len(p["res"]) == len(OUTCOME_H):
                out = {"ret_bps": p["res"], "mfe_bps": round((p["mx"] / p["price"] - 1) * 1e4, 2),
                       "mae_bps": round((p["mn"] / p["price"] - 1) * 1e4, 2)}
                if p["dir"]:
                    out["acierto_dir"] = {h: (v * p["dir"] > 0) for h, v in p["res"].items()}
                self.store.set_alert_outcome(p["id"], out)
            else:
                keep.append(p)
        self.pending = keep
        self._paper_track(now, price)

    # --- paper trading ---
    def _paper_open(self, a: dict, s: dict) -> None:
        h = a["horizon"]
        if h == "30s" or h in self.paper_open or a["intensity"] < self.cfg.paper_min_intensity or not s.get("stop"):
            return
        slip = self.cfg.slippage_bps / 1e4
        entry = a["price"] * (1 + slip * a["dir"])
        pos = {"horizon": h, "side": a["dir"], "open_t": a["t"], "entry": entry, "stop": s["stop"],
               "intensity": a["intensity"]}
        pos["id"] = self.store.insert_paper(pos)
        self.paper_open[h] = pos

    def _paper_track(self, now: int, price: float) -> None:
        fee, slip = self.cfg.fee_bps, self.cfg.slippage_bps
        for h, pos in list(self.paper_open.items()):
            hit_stop = (price <= pos["stop"]) if pos["side"] > 0 else (price >= pos["stop"])
            expired = now - pos["open_t"] >= HORIZONS[h]
            if hit_stop or expired:
                exit_px = price * (1 - slip / 1e4 * pos["side"])
                gross = (exit_px / pos["entry"] - 1) * 1e4 * pos["side"]
                self.store.close_paper(pos["id"], now, exit_px, round(gross - 2 * fee, 2), "stop" if hit_stop else "horizonte")
                del self.paper_open[h]

    async def _telegram(self, a: dict) -> None:
        arrow = "🟢" if (a.get("dir") or 0) > 0 else "🔴" if (a.get("dir") or 0) < 0 else "🟡"
        txt = f"{arrow} {a['title']}\nPrecio: {a['price']:,.1f}\n{a['text']}"
        try:
            await self._tg.post(f"https://api.telegram.org/bot{self.cfg.telegram_token}/sendMessage",
                                json={"chat_id": self.cfg.telegram_chat, "text": txt[:4000]})
        except httpx.HTTPError as e:   # nunca tumba el motor por Telegram
            log.warning("Telegram falló: %s", type(e).__name__)


def paper_stats(rows: list[dict]) -> dict:
    closed = [r for r in rows if r["net_bps"] is not None]
    if not closed:
        return {"n": 0}
    pnl = [r["net_bps"] for r in reversed(closed)]   # orden cronológico
    eq, peak, mdd = 0.0, 0.0, 0.0
    for x in pnl:
        eq += x
        peak = max(peak, eq)
        mdd = min(mdd, eq - peak)
    wins = sum(1 for x in pnl if x > 0)
    return {"n": len(pnl), "win_rate": round(wins / len(pnl), 3), "total_bps": round(eq, 1),
            "avg_bps": round(eq / len(pnl), 2), "max_dd_bps": round(mdd, 1), "open": len(rows) - len(closed),
            "updated": int(time.time() * 1000)}
