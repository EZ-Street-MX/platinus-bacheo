"""Asistente de trading para principiantes: traduce las señales a COMPRAR (long) / VENDER (short) / ESPERAR,
con un plan concreto (entrada, stop, objetivos) y lleva su propio historial verificable.

Principios:
- Por defecto ESPERAR. Solo recomienda entrar cuando 5m, 15m y 1h no se contradicen y la relación
  beneficio/riesgo neta de comisiones es >= 1.5.
- No persigue movimientos que ya ocurrieron (> 2.5 ATR en 5 min).
- Con datos atrasados o libro desincronizado: no opera.
- "Confianza" = grado de acuerdo entre señales, NO probabilidad. La probabilidad solo aparece con calibración real.
- Nunca ejecuta órdenes: solo recomienda. Cada recomendación se registra y se evalúa contra el precio real.
"""
from __future__ import annotations

import math

import json
from pathlib import Path

from .config import ROOT, Settings
from .storage import Store

WEIGHTS = (("5m", 0.35), ("15m", 0.40), ("1h", 0.25))
ENTER, WATCH, EXIT_FLIP = 0.35, 0.20, 0.20
MAX_HOLD_MS = 90 * 60_000
EXIT_SHOW_MS = 5 * 60_000   # la orden de salir se muestra 5 min
COOLDOWN_MS = 120_000
SMOOTH_TAU_MS = 30_000  # suavizado del compuesto: el ruido segundo a segundo no cambia la recomendación
DIR_HYST = 0.08         # para cambiar de dirección, el compuesto suavizado debe cruzar ±0.08 al lado contrario
CONFIRM_MS = 20_000     # una nueva dirección/estado debe sostenerse 20 s antes de mostrarse (con datos densos)
MIN_HOLD_MS = 180_000   # evita cambiar de opinión cada pocos segundos

SIMPLE = {  # explicación para principiantes por detector y dirección
    ("flujo_agresivo", 1): "Hay más gente comprando con urgencia que vendiendo.",
    ("flujo_agresivo", -1): "Hay más gente vendiendo con urgencia que comprando.",
    ("volumen_anormal", 1): "Entró muchísimo volumen de compra de golpe.",
    ("volumen_anormal", -1): "Entró muchísimo volumen de venta de golpe.",
    ("absorcion", 1): "Los vendedores empujan pero el precio no baja: alguien grande está comprando.",
    ("absorcion", -1): "Los compradores empujan pero el precio no sube: alguien grande está vendiendo.",
    ("divergencia_cvd", 1): "El precio baja, pero cada vez con menos vendedores (se agota la caída).",
    ("divergencia_cvd", -1): "El precio sube, pero cada vez con menos compradores (se agota la subida).",
    ("ruptura", 1): "El precio rompió un techo importante con fuerza.",
    ("ruptura", -1): "El precio rompió un piso importante con fuerza.",
    ("trampa", 1): "Fue una falsa caída: el precio recuperó el piso rápidamente.",
    ("trampa", -1): "Fue una falsa subida: el precio regresó bajo el techo rápidamente.",
    ("tendencia", 1): "La tendencia general es de subida.",
    ("tendencia", -1): "La tendencia general es de bajada.",
    ("rsi_extremo", 1): "Bajó demasiado rápido; suele haber rebote.",
    ("rsi_extremo", -1): "Subió demasiado rápido; suele haber corrección.",
    ("desequilibrio_libro", 1): "Hay más órdenes de compra esperando cerca del precio.",
    ("desequilibrio_libro", -1): "Hay más órdenes de venta esperando cerca del precio.",
    ("muro", 1): "Hay una orden de compra gigante abajo que funciona como piso.",
    ("muro", -1): "Hay una orden de venta gigante arriba que funciona como techo.",
    ("ordenes_grandes", 1): "Las 'ballenas' (operaciones gigantes) están comprando.",
    ("ordenes_grandes", -1): "Las 'ballenas' (operaciones gigantes) están vendiendo.",
    ("cascada_liquidaciones", 1): "Se está obligando a cerrar a quienes apostaban a la baja: eso empuja el precio hacia arriba.",
    ("cascada_liquidaciones", -1): "Se está obligando a cerrar a quienes apostaban al alza: eso empuja el precio hacia abajo.",
    ("liquidaciones", 1): "Algunos que apostaban a la baja están siendo liquidados.",
    ("liquidaciones", -1): "Algunos que apostaban al alza están siendo liquidados.",
    ("open_interest", 1): "Entra dinero nuevo apostando a la subida.",
    ("open_interest", -1): "Entra dinero nuevo apostando a la bajada.",
    ("funding_extremo", 1): "Demasiada gente apuesta a la baja: puede haber un rebote brusco.",
    ("funding_extremo", -1): "Demasiada gente apuesta al alza: puede haber una caída brusca.",
}


def simple_text(key: str, d: int, fallback: str) -> str:
    return SIMPLE.get((key, d), fallback)


def load_validation(data_dir: Path = ROOT / "data") -> dict:
    """¿Está el asistente comprobado con datos REALES? Lee el reporte de backtest (15m es el horizonte del plan)."""
    p = Path(data_dir) / "backtest_report.json"
    try:
        rep = json.loads(p.read_text())
    except (OSError, ValueError):
        return {"ok": False, "note": "Todavía no se ha comprobado con datos históricos reales."}
    if "SINTÉTICO" in rep.get("fuente", ""):
        return {"ok": False, "note": "Solo hay pruebas con datos sintéticos: no está comprobado."}
    h = rep.get("asistente")
    if not h:   # se exige el backtest de la REGLA COMPLETA del asistente, no solo de las señales sueltas
        return {"ok": False, "note": "Falta el backtest de la regla completa del asistente con datos reales."}
    oos, comp = h.get("fuera_de_muestra", {}), h.get("comparacion", {})
    good = oos.get("n", 0) >= 100 and (oos.get("neto_medio_bps") or 0) > 0 and (1.0 if comp.get("p_valor_vs_aleatorio") is None else comp["p_valor_vs_aleatorio"]) < 0.05
    if good:
        return {"ok": True, "note": f"Comprobado en histórico real: {oos['n']} operaciones fuera de muestra, "
                                    f"acierto {oos['acierto_dir'] * 100:.0f}%, {oos['neto_medio_bps']:.1f} bps netos por operación."}
    return {"ok": False, "note": "El histórico real NO mostró ventaja suficiente después de comisiones. Úsalo solo para practicar."}


class Advisor:
    def __init__(self, cfg: Settings, store: Store):
        self.cfg, self.store = cfg, store
        self.pos: dict | None = None
        self.last_exit_ms = -10**15
        self.last_change_ms = 0
        self.validation = load_validation(cfg.calibration_path.parent)
        self.listeners: list = []
        self.last_action = "ESPERAR"
        self.comp_s: float | None = None        # compuesto suavizado (EMA en tiempo)
        self.last_t: int | None = None
        self.dir = 0                            # dirección mostrada (con histéresis)
        self.level = 0                          # 0 esperar, 1 vigilar, 2 entrar (nivel sostenido)
        self.cand: tuple | None = None          # (dir, level, desde_ms) candidato pendiente de confirmar
        self.last_exit: dict | None = None     # la orden SALIR se mantiene visible un rato
        self.pos = self._restore()
        row = self.store.db.execute("SELECT MAX(close_t) FROM advice").fetchone()
        if row and row[0]:
            self.last_exit_ms = int(row[0])

    # ---------- persistencia ----------
    def _restore(self) -> dict | None:
        row = self.store.db.execute("SELECT id, side, open_t, entry, stop, tp1, tp2 FROM advice WHERE close_t IS NULL "
                                    "ORDER BY id DESC LIMIT 1").fetchone()
        if not row:
            return None
        k = ("id", "side", "open_t", "entry", "stop", "tp1", "tp2")
        p = dict(zip(k, row))
        p["be"] = p["stop"] == p["entry"]
        p["risk"] = abs(p["entry"] - p["stop"])
        return p

    def _close(self, now: int, price: float, why: str) -> dict:
        p = self.pos
        cost = 2 * (self.cfg.fee_bps + self.cfg.slippage_bps) / 1e4
        ret = (price / p["entry"] - 1) * p["side"] - cost
        self.store.db.execute("UPDATE advice SET close_t=?, exit=?, result_pct=?, why_exit=? WHERE id=?",
                              (now, price, ret * 100, why, p["id"]))
        self.store.db.commit()
        self.pos, self.last_exit_ms, self.last_change_ms = None, now, now
        return {"result_pct": round(ret * 100, 3), "why": why}

    def history(self, limit: int = 30) -> dict:
        rows = self.store.db.execute("SELECT id, side, open_t, entry, stop, tp1, tp2, close_t, exit, result_pct, why_exit "
                                     "FROM advice ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        k = ("id", "side", "open_t", "entry", "stop", "tp1", "tp2", "close_t", "exit", "result_pct", "why")
        items = [dict(zip(k, r)) for r in rows]
        closed = [x for x in items if x["result_pct"] is not None]
        wins = sum(1 for x in closed if x["result_pct"] > 0)
        return {"items": items, "n": len(closed), "wins": wins,
                "net_pct": round(sum(x["result_pct"] for x in closed), 3) if closed else 0.0}

    # ---------- decisión ----------
    def update(self, now: int, price: float, sigs: dict, data_ok: bool, data_note: str) -> dict:
        avail = [(h, w) for h, w in WEIGHTS if sigs.get(h, {}).get("phase") not in (None, "calentando")]
        hz = {h: {"bias": sigs[h]["bias"], "intensity": sigs[h]["intensity"]} for h in ("1m", "5m", "15m", "1h") if h in sigs}
        base = {"t": now, "price": price, "horizons": hz, "validated": self.validation}
        if self.pos and (not data_ok or len(avail) < 2):
            p = self.pos
            return {**base, "action": "LONG" if p["side"] > 0 else "SHORT", "state": "sin_datos",
                    "headline": "Datos sin actualizar: vigila tu stop tú mismo",
                    "reason": (f"No llegan datos frescos ({data_note or 'reconectando'}). No puedo comprobar tu stop ni tus "
                               f"objetivos. Mantén tu stop en {p['stop']:,.1f} en Binance."),
                    "why": [], "blocks": [], "confidence": None,
                    "plan": {"entry": p["entry"], "stop": p["stop"], "tp1": p["tp1"], "tp2": p["tp2"], "rr": None,
                             "side": p["side"]}}
        if self.last_exit and now - self.last_exit["t"] < EXIT_SHOW_MS:
            return {**self.last_exit, "t": now, "price": price, "horizons": hz}
        if len(avail) < 2:
            return {**base, "action": "ESPERAR", "headline": "Preparándome…",
                    "reason": "Estoy reuniendo datos del mercado. En unos minutos tendré una recomendación.",
                    "why": [], "blocks": [], "plan": None, "confidence": None}
        tot = sum(w for _, w in avail)
        raw = sum(sigs[h]["score"] * w for h, w in avail) / tot
        comp, d, dense = self._stabilize(now, raw)
        s5, s15, s1h = sigs.get("5m", {}), sigs.get("15m", {}), sigs.get("1h", {})
        agree = sum(1 for h, _ in avail if (sigs[h]["score"] > 0.1) == (d > 0) and abs(sigs[h]["score"]) > 0.1)
        conf_score = int(min(100, abs(comp) * 120 + agree * 8))
        conf = {"label": "Alta" if conf_score >= 65 else "Media" if conf_score >= 40 else "Baja", "score": conf_score,
                "note": f"{agree} de {len(avail)} temporalidades coinciden. Es acuerdo entre señales, no una probabilidad."}
        why = self._why(sigs, d)

        # ---- posición abierta: gestionar ----
        if self.pos:
            p = self.pos
            side = p["side"]
            msg = None
            if (price - p["stop"]) * side <= 0:
                res = self._close(now, price, "stop")
                msg = ("SALIR", f"Se tocó el stop. Resultado: {res['result_pct']:+.2f}%. Perder poco es parte del plan.")
            elif (price - p["tp2"]) * side >= 0:
                res = self._close(now, price, "objetivo 2")
                msg = ("SALIR", f"¡Objetivo final alcanzado! Resultado: {res['result_pct']:+.2f}%.")
            elif now - p["open_t"] >= MAX_HOLD_MS:
                res = self._close(now, price, "tiempo")
                msg = ("SALIR", f"Pasaron 90 min sin llegar al objetivo; mejor cerrar. Resultado: {res['result_pct']:+.2f}%.")
            elif comp * side <= -EXIT_FLIP and now - p["open_t"] >= MIN_HOLD_MS:
                res = self._close(now, price, "señales cambiaron")
                msg = ("SALIR", f"Las señales cambiaron en contra. Cierra ahora. Resultado: {res['result_pct']:+.2f}%.")
            if msg:
                self.last_exit = {**base, "action": msg[0], "state": "salir", "headline": "Cierra la operación",
                                  "reason": msg[1], "why": why, "blocks": [], "plan": None, "confidence": conf}
                return self._emit(self.last_exit)
            if not p["be"] and (price - p["tp1"]) * side >= 0:
                p["be"] = True
                p["stop"] = p["entry"]
                self.store.db.execute("UPDATE advice SET stop=? WHERE id=?", (p["stop"], p["id"]))
                self.store.db.commit()
            pnl = ((price / p["entry"] - 1) * side) * 100
            act = "LONG" if side > 0 else "SHORT"
            return {**base, "action": act, "state": "activa",
                    "headline": f"Mantén tu {'compra (long)' if side > 0 else 'venta (short)'}",
                    "reason": (f"Vas {pnl:+.2f}%. " + ("Ya alcanzaste el objetivo 1: mueve TÚ tu stop a tu precio de entrada en Binance "
                                                         "(yo no muevo órdenes). Así el riesgo queda casi en cero." if p["be"] else
                                                         "Respeta el stop; no lo muevas en contra.")),
                    "why": why, "blocks": [], "confidence": conf, "pnl_pct": round(pnl, 3),
                    "plan": {"entry": p["entry"], "stop": p["stop"], "tp1": p["tp1"], "tp2": p["tp2"],
                             "rr": round(abs(p["tp2"] - p["entry"]) / p["risk"], 2) if p["risk"] else None, "side": side}}

        # ---- sin posición: ¿entrar? ----
        blocks = []
        if not data_ok:
            blocks.append(f"Los datos llegan con retraso ({data_note}). No operes con información vieja.")
        if s15.get("bias") == ("bajista" if d > 0 else "alcista"):
            blocks.append("La tendencia de 15 minutos va en sentido contrario.")
        if s1h.get("bias") == ("bajista" if d > 0 else "alcista") and s1h.get("intensity", 0) >= 35:
            blocks.append("La tendencia de 1 hora va en contra con fuerza.")
        chase = s5.get("phase") == "en_curso" and abs(s5.get("moved_atr") or 0) >= 2.5
        if chase:
            blocks.append("El precio ya se movió mucho en poco tiempo: entrar ahora es perseguirlo. Mejor esperar un retroceso.")
        if any(e["key"] == "patron_spoofing" for e in s5.get("context", [])):
            blocks.append("Hay órdenes falsas (aparecen y desaparecen) en el libro: el mercado está engañoso.")
        if now - self.last_exit_ms < COOLDOWN_MS:
            blocks.append("Acabas de cerrar una operación: espera un par de minutos antes de la siguiente.")
        plan = self._plan(price, d, s15 if s15.get("stop") else s5)
        if plan is None:
            blocks.append("No hay un punto claro para el stop.")
        elif plan["rr"] < 1.5:
            blocks.append(f"La ganancia posible no compensa el riesgo (relación {plan['rr']:.1f} a 1, mínimo 1.5).")

        word = "subida" if d > 0 else "bajada"
        if self.level >= 2 and not blocks:
            p = plan
            cur = self.store.db.execute("INSERT INTO advice(side, open_t, entry, stop, tp1, tp2, comp) VALUES(?,?,?,?,?,?,?)",
                                        (d, now, p["entry"], p["stop"], p["tp1"], p["tp2"], comp))
            self.store.db.commit()
            self.pos = {"id": cur.lastrowid, "side": d, "open_t": now, "entry": p["entry"], "stop": p["stop"],
                        "tp1": p["tp1"], "tp2": p["tp2"], "be": False, "risk": abs(p["entry"] - p["stop"])}
            self.last_change_ms = now
            act = "LONG" if d > 0 else "SHORT"
            return self._emit({**base, "action": act, "state": "nueva",
                               "headline": "COMPRA (long): puede subir" if d > 0 else "VENDE (short): puede bajar",
                               "reason": f"Las señales apuntan a {word} y el riesgo está controlado. " + (why[0] if why else ""),
                               "why": why, "blocks": [], "plan": {**plan, "side": d}, "confidence": conf})
        if self.level >= 1:
            return {**base, "action": "VIGILAR", "dir": d,
                    "headline": f"Posible {'compra' if d > 0 else 'venta'} en formación",
                    "reason": "Todavía no entres. " + (blocks[0] if blocks else "Las señales aún no son suficientemente fuertes."),
                    "why": why, "blocks": blocks, "plan": {**plan, "side": d} if plan else None, "confidence": conf}
        comp_ctx = any(e["key"] == "compresion_volatilidad" for e in s15.get("context", []))
        return {**base, "action": "ESPERAR", "headline": "Espera, no hay oportunidad clara",
                "reason": ("El mercado está muy quieto: suele preceder un movimiento fuerte. Te aviso cuando arranque."
                           if comp_ctx else "Las señales están mezcladas. No operar también es una decisión inteligente."),
                "why": why, "blocks": blocks, "plan": None, "confidence": conf}

    def _stabilize(self, now: int, raw: float) -> tuple[float, int, bool]:
        """Suaviza el compuesto y aplica histéresis + confirmación para que la recomendación no salte cada segundo.
        Con actualizaciones espaciadas (≥ 60 s, p. ej. el backtest en cierres de 5 m) no suaviza ni espera: decide al cierre."""
        dt = None if self.last_t is None else now - self.last_t
        dense = dt is not None and 0 <= dt < 60_000
        if self.comp_s is None or not dense:
            self.comp_s = raw
        else:
            self.comp_s += (1 - math.exp(-dt / SMOOTH_TAU_MS)) * (raw - self.comp_s)
        self.last_t = now
        c = self.comp_s
        nd = (1 if c > 0 else -1) if self.dir == 0 else (-self.dir if c * self.dir < -DIR_HYST else self.dir)
        lvl = 0 if c * nd <= 0 else 2 if abs(c) >= ENTER else 1 if abs(c) >= WATCH else 0
        target = (nd, lvl)
        if target == (self.dir, self.level):
            self.cand = None
        elif not dense or self.dir == 0:
            self.dir, self.level, self.cand = nd, lvl, None
        else:
            if self.cand is None or self.cand[:2] != target:
                self.cand = (nd, lvl, now)
            need = CONFIRM_MS if (lvl > self.level or nd != self.dir) else CONFIRM_MS // 2
            if now - self.cand[2] >= need:
                self.dir, self.level, self.cand = nd, lvl, None
        return c, self.dir, dense

    def _plan(self, price: float, d: int, s: dict) -> dict | None:
        stop = s.get("stop")
        atr = s.get("atr") or 0
        if not stop or not atr or (price - stop) * d <= 0:
            return None
        risk = abs(price - stop)
        cost = price * 2 * (self.cfg.fee_bps + self.cfg.slippage_bps) / 1e4
        tp1 = price + d * 1.5 * risk
        tp2 = price + d * 2.5 * risk
        # Si hay una resistencia/soporte antes del objetivo final, el objetivo se ajusta a ese nivel
        lv = s.get("levels", {}).get("resistances" if d > 0 else "supports", [])
        near = [x for x in lv if (x - price) * d > 1.2 * risk]
        if near:
            tp2 = min(tp2, near[0]) if d > 0 else max(tp2, near[0])
        tp2 = max(tp2, tp1) if d > 0 else min(tp2, tp1)
        rr = (abs(tp2 - price) - cost) / (risk + cost)
        return {"entry": round(price, 1), "stop": round(stop, 1), "tp1": round(tp1, 1), "tp2": round(tp2, 1),
                "rr": round(rr, 2), "risk_pct": round(risk / price * 100, 3)}

    def _why(self, sigs: dict, d: int) -> list[str]:
        seen, out = set(), []
        for h in ("15m", "5m", "1h", "1m"):
            for e in sigs.get(h, {}).get("pro", []) if sigs.get(h, {}).get("bias") != "neutral" else []:
                if e["dir"] == d and e["key"] not in seen:
                    seen.add(e["key"])
                    out.append(simple_text(e["key"], e["dir"], e["text"]))
        for h in ("15m", "5m"):
            for e in sigs.get(h, {}).get("contra", []) + sigs.get(h, {}).get("pro", []):
                if e["dir"] == -d and e["key"] not in seen:
                    seen.add(e["key"])
                    out.append("⚠ " + simple_text(e["key"], e["dir"], e["text"]))
        return out[:5]

    def _emit(self, adv: dict) -> dict:
        if adv.get("state") in ("nueva", "salir"):   # solo se notifica entrar o salir (sin ruido)
            for cb in self.listeners:
                cb(adv)
        self.last_action = adv["action"]
        return adv
