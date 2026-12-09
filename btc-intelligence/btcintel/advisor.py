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

from . import prefs as pf
from .config import ROOT, Settings
from .storage import Store

WEIGHTS = (("5m", 0.35), ("15m", 0.40), ("1h", 0.25))   # valores del estilo "intradia" (ver prefs.STYLES)
ENTER, WATCH, EXIT_FLIP = 0.35, 0.20, 0.20            # ENTER/WATCH ahora salen de la frecuencia (prefs.FREQS)
MAX_HOLD_MS = 90 * 60_000
STRONG_LEVEL = 0.4          # fuerza mínima (levels.py) para usar un nivel como objetivo final
MAGNET_MIN_USD = 5e6        # imán de liquidación estimado mínimo
TARGET_MIN_R, TARGET_MAX_R = 2.0, 6.0   # el nivel debe estar más allá de 2R y antes de 6R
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


def load_validation(data_dir: Path = ROOT / "data", prefs: dict | None = None) -> dict:
    """¿Está el asistente comprobado con datos REALES? Lee el reporte de backtest (15m es el horizonte del plan)."""
    p = Path(data_dir) / "backtest_report.json"
    try:
        rep = json.loads(p.read_text())
        if not isinstance(rep, dict):
            raise ValueError
    except (OSError, ValueError):
        return {"ok": False, "note": "Todavía no se ha comprobado con datos históricos reales."}
    if "SINTÉTICO" in rep.get("fuente", ""):
        return {"ok": False, "note": "Solo hay pruebas con datos sintéticos: no está comprobado."}
    h = rep.get("asistente")
    if prefs is not None:   # con varias combinaciones (--barrer) "comprobado" aplica SOLO a la combinación elegida por el usuario
        key = f"{prefs['estilo']}/{prefs['frecuencia']}"
        combo = (rep.get("asistente_combinaciones") or {}).get(key)
        if combo:
            h = combo
        elif h and h.get("estilo") is not None and (h["estilo"], h.get("frecuencia")) != (prefs["estilo"], prefs["frecuencia"]):
            return {"ok": False, "note": f"El backtest real no incluye la combinación elegida ({key}). Ejecuta el barrido (--barrer)."}
        elif h and h.get("estilo") is None and prefs["estilo"] != "intradia":   # reporte antiguo = estilo intradía
            return {"ok": False, "note": f"El backtest real es de otro estilo, no de {key}."}
    if not h:   # se exige el backtest de la REGLA COMPLETA del asistente, no solo de las señales sueltas
        return {"ok": False, "note": "Falta el backtest de la regla completa del asistente con datos reales."}
    oos, comp = h.get("fuera_de_muestra", {}), h.get("comparacion", {})
    good = oos.get("n", 0) >= 100 and (oos.get("neto_medio_bps") or 0) > 0 and (1.0 if comp.get("p_valor_vs_aleatorio") is None else comp["p_valor_vs_aleatorio"]) < 0.05
    if good:
        return {"ok": True, "note": f"Comprobado en histórico real: {oos['n']} operaciones fuera de muestra, "
                                    f"acierto {oos['acierto_dir'] * 100:.0f}%, {oos['neto_medio_bps']:.1f} bps netos por operación."}
    return {"ok": False, "note": "El histórico real NO mostró ventaja suficiente después de comisiones. Úsalo solo para practicar."}


class Advisor:
    def __init__(self, cfg: Settings, store: Store, prefs: dict | None = None, prefs_path: Path | None = None):
        self.cfg, self.store = cfg, store
        self.prefs_path, self._prefs_mtime = (Path(prefs_path) if prefs_path else None), None
        self.set_prefs(prefs or (pf.load(self.prefs_path) if self.prefs_path else None))
        self.pos: dict | None = None
        self.last_exit_ms = -10**15
        self.last_change_ms = 0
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

    # ---------- preferencias ----------
    def set_prefs(self, prefs: dict | None) -> None:
        self.prefs = pf.validate(prefs or pf.DEFAULT)
        self.sty = pf.style_params(self.prefs["estilo"])
        self.frq = pf.freq_params(self.prefs["frecuencia"])
        self.enter, self.watch = self.frq["enter"], self.frq["watch"]
        self.validation = load_validation(self.cfg.calibration_path.parent, self.prefs)

    def _sync_prefs(self) -> None:
        """Si data/prefs.json cambió (otro proceso o la web), se vuelve a leer."""
        if not self.prefs_path:
            return
        try:
            m = self.prefs_path.stat().st_mtime_ns
        except OSError:
            return
        if m != self._prefs_mtime:
            self._prefs_mtime = m
            self.set_prefs(pf.load(self.prefs_path))

    @staticmethod
    def _dur(ms: int) -> str:
        m = ms // 60_000
        return f"{m // 60} h" if m >= 120 and m % 60 == 0 else f"{m} min"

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
    def update(self, now: int, price: float, sigs: dict, data_ok: bool, data_note: str, ctx: dict | None = None) -> dict:
        """`ctx` (opcional): {"niveles": [niveles de levels.py], "liq": magnets(), "estructura_4h": {...}} para el objetivo final."""
        self._sync_prefs()
        sty = self.sty
        avail = [(h, w) for h, w in sty["weights"] if sigs.get(h, {}).get("phase") not in (None, "calentando")]
        hz = {h: {"bias": sigs[h]["bias"], "intensity": sigs[h]["intensity"]} for h in ("1m", "5m", "15m", "1h", "4h", "1d") if h in sigs}
        base = {"t": now, "price": price, "horizons": hz, "validated": self.validation, "prefs": self.prefs}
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
        s5, s15 = sigs.get("5m", {}), sigs.get("15m", {})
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
            elif now - p["open_t"] >= p.get("max_hold_ms", sty["max_hold_ms"]):
                res = self._close(now, price, "tiempo")
                msg = ("SALIR", f"Pasaron {self._dur(p.get('max_hold_ms', sty['max_hold_ms']))} sin llegar al objetivo; mejor cerrar. Resultado: {res['result_pct']:+.2f}%.")
            elif comp * side <= -EXIT_FLIP and now - p["open_t"] >= sty["min_hold_ms"]:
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
                             "rr": round(abs(p["tp2"] - p["entry"]) / p["risk"], 2) if p["risk"] else None, "side": side,
                             "tp2_nota": p.get("tp2_nota")}}

        # ---- sin posición: ¿entrar? ----
        blocks = []
        if not data_ok:
            blocks.append(f"Los datos llegan con retraso ({data_note}). No operes con información vieja.")
        against = "bajista" if d > 0 else "alcista"
        for h, txt, strong in (("15m", "La tendencia de 15 minutos va en sentido contrario.", False),
                               ("1h", "La tendencia de 1 hora va en contra con fuerza.", True),
                               ("4h", "La tendencia de 4 horas va en sentido contrario.", False),
                               ("1d", "La tendencia diaria va en contra con fuerza.", True)):
            sg = sigs.get(h, {})
            if h in sty["block"] and sg.get("bias") == against and (not strong or sg.get("intensity", 0) >= 35):
                blocks.append(txt)
        sc = sigs.get(sty["chase_hz"], {})
        chase = sc.get("phase") == "en_curso" and abs(sc.get("moved_atr") or 0) >= 2.5
        if chase:
            blocks.append("El precio ya se movió mucho en poco tiempo: entrar ahora es perseguirlo. Mejor esperar un retroceso.")
        if any(e["key"] == "patron_spoofing" for e in s5.get("context", [])):
            blocks.append("Hay órdenes falsas (aparecen y desaparecen) en el libro: el mercado está engañoso.")
        if now - self.last_exit_ms < sty["cooldown_ms"]:
            blocks.append("Acabas de cerrar una operación: espera un par de minutos antes de la siguiente.")
        plan = self._plan(price, d, next((sigs[h] for h in sty["stop_hz"] if sigs.get(h, {}).get("stop")), {}), ctx)
        rr_min = self.frq["rr_min"]
        if plan is None:
            blocks.append("No hay un punto claro para el stop.")
        elif plan.get("small_move"):
            blocks.append(f"El movimiento esperado es menor al mínimo adaptativo de {plan['tp1_min_pct']:.2f} % (el siguiente obstáculo está a "
                          f"{plan['move_pct']:.2f} %): no vale la pena entrar.")
        elif plan.get("too_wide"):
            blocks.append(f"El stop necesario queda demasiado lejos para un objetivo de hasta {sty['tp2_max_pct']:g} %.")
        elif plan["rr"] < rr_min:
            blocks.append(f"La ganancia posible no compensa el riesgo (relación {plan['rr']:.1f} a 1, mínimo {rr_min:g}).")

        word = "subida" if d > 0 else "bajada"
        if self.level >= 2 and not blocks:
            p = plan
            cur = self.store.db.execute("INSERT INTO advice(side, open_t, entry, stop, tp1, tp2, comp) VALUES(?,?,?,?,?,?,?)",
                                        (d, now, p["entry"], p["stop"], p["tp1"], p["tp2"], comp))
            self.store.db.commit()
            self.pos = {"id": cur.lastrowid, "side": d, "open_t": now, "entry": p["entry"], "stop": p["stop"],
                        "tp1": p["tp1"], "tp2": p["tp2"], "be": False, "risk": abs(p["entry"] - p["stop"]),
                        "max_hold_ms": sty["max_hold_ms"], "tp2_nota": p.get("tp2_nota")}
            self.last_change_ms = now
            act = "LONG" if d > 0 else "SHORT"
            return self._emit({**base, "action": act, "state": "nueva",
                               "headline": "COMPRA (long): puede subir" if d > 0 else "VENDE (short): puede bajar",
                               "reason": f"Las señales apuntan a {word} y el riesgo está controlado. " + (why[0] if why else "")
                                         + (f" Objetivo final en {p['tp2_nota']}." if p.get("tp2_nota") else ""),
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
        lvl = 0 if c * nd <= 0 else 2 if abs(c) >= self.enter else 1 if abs(c) >= self.watch else 0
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

    def _strong_target(self, price: float, d: int, risk: float, ctx: dict | None) -> tuple[float, str] | None:
        """Nivel fuerte (levels.py) o imán de liquidación estimado entre 2R y 6R en la dirección: el más cercano."""
        if not ctx or not risk:
            return None
        lo, hi = TARGET_MIN_R * risk, TARGET_MAX_R * risk
        if self.sty.get("tp2_max_pct"):
            hi = min(hi, price * self.sty["tp2_max_pct"] / 100)
        cands = []
        for x in ctx.get("niveles") or []:
            dist = (x["price"] - price) * d
            if x.get("strength", 0) >= STRONG_LEVEL and lo < dist < hi:
                cands.append((dist, x["price"], self._level_name(x)))
        mg = (ctx.get("liq") or {}).get("up" if d > 0 else "down") or []
        for m in mg:
            dist = (m["price"] - price) * d
            if m.get("usd", 0) >= MAGNET_MIN_USD and lo < dist < hi:
                cands.append((dist, m["price"], "el imán de liquidaciones estimado"))
        if not cands:
            return None
        _, px, name = min(cands)
        return px, f"{name} {px:,.0f}"

    @staticmethod
    def _level_name(x: dict) -> str:
        lab, kind = x.get("label", ""), x.get("kind", "")
        if kind in ("high", "low") and "ant" in lab:
            return "el máximo de ayer" if kind == "high" else "el mínimo de ayer"
        if kind in ("high", "low"):
            return ("el máximo " if kind == "high" else "el mínimo ") + lab.split(" ", 1)[-1].replace("día", "de hoy") if lab else "un nivel clave"
        return f"el nivel {lab}" if lab else "un nivel clave"

    def targets(self, price: float, d: int, risk: float, s: dict | None, ctx: dict | None = None) -> dict:
        """Múltiplos de R del estilo. El objetivo final se ajusta a una resistencia/soporte cercano o, si no hay, a un nivel
        fuerte entre 2R y 6R (o 5 % en estilo largo). El final nunca queda antes del 1. Estilo largo: tp1 >= max(4 x costos, 0.6 x ATR) (adaptativo).
        Devuelve {tp1, tp2, nota, move_pct (recorrido al objetivo final antes de subirlo al mínimo), small_move, too_wide}."""
        sty = self.sty
        r1, r2 = sty["r"]
        d1, d2 = r1 * risk, r2 * risk
        cap = sty.get("tp2_max_pct")
        # mínimo adaptativo (sin % fijo): max(4 x costos ida y vuelta, 0.6 x ATR de la señal del estilo)
        cost_rt = price * 2 * (self.cfg.fee_bps + self.cfg.slippage_bps) / 1e4
        floor_px = max(4 * cost_rt, 0.6 * float((s or {}).get("atr") or 0)) if sty.get("tp1_adaptativo") else 0.0
        floor1 = floor_px / price * 100 if floor_px else None
        if cap:
            d2 = min(d2, price * cap / 100)
        nota = None
        lv = ((s or {}).get("levels") or {}).get("resistances" if d > 0 else "supports", [])
        near = [x for x in lv if (x - price) * d > 1.2 * risk]
        if near:
            d2 = min(d2, (near[0] - price) * d)
        else:
            st = self._strong_target(price, d, risk, ctx)
            if st:
                d2, nota = (st[0] - price) * d, st[1]
        move_pct = d2 / price * 100
        if floor1:
            d1 = max(d1, price * floor1 / 100)
        too_wide = bool(cap) and d1 > price * cap / 100
        d2 = max(d2, d1)
        return {"tp1": price + d * d1, "tp2": price + d * d2, "nota": nota, "move_pct": move_pct, "tp1_min_pct": floor1 or 0.0,
                "small_move": bool(floor1) and move_pct < floor1 - 1e-9, "too_wide": too_wide}

    def _min_risk(self, price: float, atr: float) -> float:
        """Distancia mínima del stop: >= ruido (ATR de la temporalidad del estilo) y >= 3 x (comisión+deslizamiento)."""
        return max(self.sty["min_atr"] * atr, price * 3 * (self.cfg.fee_bps + self.cfg.slippage_bps) / 1e4)

    def _plan(self, price: float, d: int, s: dict, ctx: dict | None = None) -> dict | None:
        stop = s.get("stop")
        atr = s.get("atr") or 0
        if not stop or not atr or (price - stop) * d <= 0:
            return None
        risk = max(abs(price - stop), self._min_risk(price, atr))
        stop = price - d * risk
        cost = price * 2 * (self.cfg.fee_bps + self.cfg.slippage_bps) / 1e4
        t = self.targets(price, d, risk, s, ctx)
        rr = (abs(t["tp2"] - price) - cost) / (risk + cost)
        return {"entry": round(price, 1), "stop": round(stop, 1), "tp1": round(t["tp1"], 1), "tp2": round(t["tp2"], 1),
                "rr": round(rr, 2), "risk_pct": round(risk / price * 100, 3), "tp2_nota": t["nota"],
                "move_pct": round(t["move_pct"], 2), "tp1_min_pct": round(t["tp1_min_pct"], 3), "small_move": t["small_move"], "too_wide": t["too_wide"],
                "estilo": self.prefs["estilo"]}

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
