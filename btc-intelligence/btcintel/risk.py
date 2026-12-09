"""Gestión de riesgo con apalancamiento: stop técnico, liquidación, pérdida/ganancia y apalancamiento máximo seguro.

Todas las cifras son en USDT para el perpetuo BTCUSDT de Binance.
- Liquidación (margen AISLADO, aproximada, sin comisiones):
    largo: P_liq = E·(1 − 1/L) / (1 − mmr)      corto: P_liq = E·(1 + 1/L) / (1 + mmr)
  mmr = tasa de margen de mantenimiento (BTCUSDT nivel 1 ≈ 0,4 %). En margen CRUZADO la liquidación depende de todo
  el saldo: si la cuenta está conectada se usa el precio de liquidación que reporta Binance.
- Apalancamiento máximo seguro: la liquidación debe quedar al menos 1,5× más lejos que el stop:
    1/L − mmr ≥ 1,5·d_stop   ⇒   L ≤ 1 / (1,5·d_stop + mmr)
"""
from __future__ import annotations

import math

MMR_BTC = 0.004
LIQ_BUFFER = 1.5
MAX_LOSS_FRAC = 0.10   # pérdida máxima recomendada si toca el stop: 10 % del monto
REC_CAP = 10   # tope recomendado para principiantes


def liquidation_price(entry: float, side: int, leverage: float, mmr: float = MMR_BTC) -> float:
    if leverage <= 1:
        return 0.0 if side > 0 else float("inf")
    if side > 0:
        return entry * (1 - 1 / leverage) / (1 - mmr)
    return entry * (1 + 1 / leverage) / (1 + mmr)


def technical_stop(price: float, side: int, sig15: dict | None, sig5: dict | None = None) -> tuple[float | None, str]:
    """Stop basado en estructura del mercado (no en el dinero): soporte/resistencia de 15m o ATR."""
    s = sig15 if sig15 and sig15.get("atr") else sig5
    if not s or not s.get("atr"):
        return None, "Aún no hay datos suficientes para calcular el stop."
    atr = float(s["atr"])
    want = "alcista" if side > 0 else "bajista"
    if s.get("bias") == want and s.get("stop") and (price - s["stop"]) * side > 0:
        stop, why = float(s["stop"]), "debajo del soporte más cercano" if side > 0 else "encima de la resistencia más cercana"
    else:
        lv = s.get("levels", {}).get("supports" if side > 0 else "resistances", [])
        near = [x for x in lv if 0 < (price - x) * side <= 3 * atr]
        if near:
            lvl = near[0]
            stop = lvl - side * 0.25 * atr
            why = f"un poco {'debajo del soporte' if side > 0 else 'encima de la resistencia'} de {lvl:,.0f}"
        else:
            stop = price - side * 1.5 * atr
            why = "a 1,5 veces el movimiento típico de 15 minutos (ATR)"
    dist = abs(price - stop)
    dist = min(max(dist, 0.75 * atr), 3 * atr)    # ni tan pegado que lo saque el ruido, ni tan lejos
    return round(price - side * dist, 1), why


def targets(price: float, side: int, stop: float, sig15: dict | None) -> tuple[float, float]:
    r = abs(price - stop)
    tp1, tp2 = price + side * 1.5 * r, price + side * 2.5 * r
    lv = (sig15 or {}).get("levels", {}).get("resistances" if side > 0 else "supports", [])
    near = [x for x in lv if (x - price) * side > 1.2 * r]
    if near:
        tp2 = min(tp2, near[0]) if side > 0 else max(tp2, near[0])
    tp2 = max(tp2, tp1) if side > 0 else min(tp2, tp1)      # el objetivo final nunca antes que el 1
    return round(tp1, 1), round(tp2, 1)


def evaluate(margin: float, leverage: float, side: int, entry: float, stop: float, tp1: float, tp2: float,
             fee_bps: float = 4.0, slip_bps: float = 1.0, mmr: float = MMR_BTC, available: float | None = None,
             liq_override: float | None = None) -> dict:
    lev = max(1.0, float(leverage))
    notional = margin * lev
    qty = notional / entry
    d_stop = abs(entry - stop) / entry
    cost = notional * 2 * (fee_bps + slip_bps) / 1e4
    loss = notional * d_stop + cost
    g1 = notional * abs(tp1 - entry) / entry - cost
    g2 = notional * abs(tp2 - entry) / entry - cost
    liq = liq_override if liq_override else liquidation_price(entry, side, lev, mmr)
    d_liq = abs(entry - liq) / entry if math.isfinite(liq) and liq > 0 else 1.0
    max_safe = max(1, math.floor(1 / (LIQ_BUFFER * d_stop + mmr))) if d_stop > 0 else 1
    # Recomendado: perder como máximo MAX_LOSS_FRAC del monto si toca el stop, sin pasar del límite seguro ni de ×20
    per_x = d_stop + 2 * (fee_bps + slip_bps) / 1e4
    rec = max(1, min(max_safe, REC_CAP, math.floor(MAX_LOSS_FRAC / per_x))) if per_x > 0 else 1
    liq_before_stop = (side > 0 and liq >= stop) or (side < 0 and liq <= stop)
    warns, level = [], "ok"
    if liq_before_stop:
        warns.append(f"PELIGRO: con ×{lev:g} te liquidan en {liq:,.0f}, ANTES de llegar al stop. Baja a ×{max_safe} o menos.")
        level = "peligro"
    elif d_liq < LIQ_BUFFER * d_stop:
        warns.append(f"La liquidación ({liq:,.0f}) está muy cerca del stop. Recomendado: máximo ×{max_safe}.")
        level = "riesgo"
    if loss / margin > 0.5 and not liq_before_stop:
        warns.append(f"Si toca el stop pierdes el {loss / margin * 100:.0f}% de tu monto. Reduce el apalancamiento.")
        level = "riesgo" if level == "ok" else level
    if lev > 20:
        warns.append("Apalancamiento extremo: un movimiento normal puede liquidarte. Para empezar usa ×10 o menos (mejor ×3 a ×5).")
        level = "peligro"
    elif lev > rec and level == "ok":
        warns.append(f"Recomendado ×{rec} o menos para que, si toca el stop, pierdas máximo el {MAX_LOSS_FRAC * 100:.0f}% de tu monto.")
        level = "riesgo"
    if available is not None and margin > available:
        warns.append(f"Tu saldo disponible en futuros es {available:,.2f} USDT: no alcanza para este monto.")
        level = "peligro"
    if g1 <= 0:
        warns.append("Las comisiones se comen la ganancia del objetivo 1: no conviene esta operación.")
        level = "riesgo" if level == "ok" else level
    return {"margin": round(margin, 2), "leverage": lev, "side": side, "entry": round(entry, 1), "stop": round(stop, 1),
            "tp1": round(tp1, 1), "tp2": round(tp2, 1), "qty_btc": round(qty, 4), "notional": round(notional, 2),
            "stop_pct": round(d_stop * 100, 3), "loss_usdt": round(loss, 2), "loss_pct_margin": round(loss / margin * 100, 1),
            "gain1_usdt": round(g1, 2), "gain2_usdt": round(g2, 2), "fees_usdt": round(cost, 2),
            "liq": round(liq, 1) if math.isfinite(liq) else None, "liq_pct": round(d_liq * 100, 2),
            "max_safe_leverage": max_safe, "rec_leverage": rec, "level": level, "warnings": warns,
            "liq_note": "aproximada (margen aislado)" if not liq_override else "dato de Binance"}


def _closing_orders(pos: dict, open_orders: list[dict]) -> list[dict]:
    closing_side = "SELL" if pos["amt"] > 0 else "BUY"
    position_side = pos.get("positionSide") or ("LONG" if pos["amt"] > 0 else "SHORT")
    return [o for o in open_orders if o.get("side") == closing_side
            and (o.get("positionSide") or "BOTH") in ("BOTH", position_side)]


def position_stops(pos: dict, open_orders: list[dict]) -> tuple[list[float], bool]:
    """Precios de stop fijo y presencia de trailing stop que cierran esta posición."""
    closing_orders = _closing_orders(pos, open_orders)
    stops = [float(o.get("stopPrice") or 0) for o in closing_orders if o.get("type") in ("STOP_MARKET", "STOP")]
    has_trailing = any(o.get("type") == "TRAILING_STOP_MARKET" for o in closing_orders)
    return [sp for sp in stops if sp > 0], has_trailing


def _stop_coverage(pos: dict, open_orders: list[dict], algo_orders_available: bool) -> dict:
    """Cantidad nominal en stops de mercado de cierre, sin estimar su ejecución."""
    position_qty = abs(pos["amt"])
    position_side = pos.get("positionSide")
    side = 1 if pos["amt"] > 0 else -1
    liquidation = pos.get("liq")
    incomplete = not algo_orders_available
    covered = 0.0
    for order in _closing_orders(pos, open_orders):
        order_type = order.get("type")
        if order_type not in STOP_TYPES:
            continue
        order_side = order.get("positionSide")
        if position_side in ("LONG", "SHORT") and order_side in (None, "BOTH"):
            incomplete = True
            continue
        if order_type != "STOP_MARKET":
            incomplete = True
            continue
        trigger = float(order.get("stopPrice") or 0)
        if not math.isfinite(trigger) or trigger <= 0:
            incomplete = True
            continue
        if liquidation and (trigger - liquidation) * side <= 0:
            continue
        if order.get("closePosition") is True:
            covered = position_qty
            break
        quantity = order.get("remainingQty", order.get("qty"))
        closes_leg = order_side == ("LONG" if side > 0 else "SHORT")
        if quantity is None or not (order.get("reduceOnly") is True or closes_leg):
            incomplete = True
            continue
        quantity = float(quantity)
        if not math.isfinite(quantity) or quantity <= 0:
            incomplete = True
            continue
        covered += quantity
    covered = min(covered, position_qty)
    if math.isclose(covered, position_qty, rel_tol=1e-9):
        covered = position_qty
        incomplete = False
    known = covered > 0 or not incomplete
    return {
        "qty_btc": round(covered, 8) if known else None,
        "position_qty_btc": position_qty,
        "pct": round(100 * covered / position_qty, 6) if known and position_qty else None,
        "complete": covered == position_qty,
        "incomplete_data": incomplete,
        "liquidation_price_available": bool(liquidation),
    }


def position_guidance(pos: dict, price: float, sigs: dict, open_orders: list[dict],
                      *, algo_orders_available: bool = True) -> dict:
    """Orienta sobre una posición real y sobre sus stops observados."""
    side = 1 if pos["amt"] > 0 else -1
    s15, s5 = sigs.get("15m", {}), sigs.get("5m", {})
    stop_sug, why = technical_stop(price, side, s15, s5)
    stops, has_trailing = position_stops(pos, open_orders)
    has_stop = True if stops or has_trailing else (False if algo_orders_available else None)
    coverage = _stop_coverage(pos, open_orders, algo_orders_available)
    msgs = []
    lev_note = ""
    if has_stop is None:
        msgs.append(("info", "No se pudo verificar tu stop: las órdenes condicionales de Binance no están disponibles."))
    elif not has_stop:
        msgs.append(("peligro", f"No tienes stop loss. Colócalo en {stop_sug:,.0f} ({why})." if stop_sug else
                     "No tienes stop loss. Coloca uno cuanto antes."))
    elif stops:
        sp = min(stops, key=lambda sp: abs(sp - price))
        if pos.get("liq") and ((side > 0 and pos["liq"] >= sp) or (side < 0 and pos["liq"] <= sp)):
            msgs.append(("peligro", f"Tu nivel de liquidación ({pos['liq']:,.0f}) está en el stop ({sp:,.0f}) o antes."))
        else:
            msgs.append(("info", f"Tienes un stop en {sp:,.0f}."))
    else:
        msgs.append(("info", "Hay una orden trailing stop con precio de disparo variable."))
    if has_stop and coverage["pct"] is not None:
        pct = f'{coverage["pct"]:g}'
        qualifier = " verificable" if coverage["incomplete_data"] else ""
        comparison = (" al comparar niveles con la liquidación" if coverage["liquidation_price_available"] else
                      " con nivel de liquidación desconocido")
        msgs.append(("info", f"Cobertura nominal{qualifier} de stops de mercado{comparison}: {pct} % de tu posición. "
                             "El disparo y el precio de ejecución pueden variar."))
    elif has_stop:
        msgs.append(("info", "No se pudo verificar cuánto de tu posición cubren los stops de mercado."))
    against = sum(1 for h in ("5m", "15m", "1h") if sigs.get(h, {}).get("bias") == ("bajista" if side > 0 else "alcista")
                  and sigs[h].get("intensity", 0) >= 35)
    favor = sum(1 for h in ("5m", "15m", "1h") if sigs.get(h, {}).get("bias") == ("alcista" if side > 0 else "bajista"))
    if against >= 2:
        msgs.append(("riesgo", "Las señales se voltearon EN CONTRA de tu posición. Considera cerrar o ajustar el stop."))
    elif favor >= 2:
        msgs.append(("ok", "Las señales siguen a favor de tu posición."))
    else:
        msgs.append(("info", "Señales mixtas: respeta tu stop y no agregues más."))
    mark, liquidation = pos.get("mark") or 0.0, pos.get("liq") or 0.0
    if 0 < liquidation < math.inf:
        if 0 < mark < math.inf:
            distance = (mark - liquidation) * side / mark * 100
            if distance <= 0:
                lev_note = "El precio de marca alcanzó o cruzó el nivel de liquidación informado."
            else:
                lev_note = f"Liquidación a {distance:.1f} % del precio de marca."
            msgs.append(("peligro" if distance < 3 else "info", lev_note))
        else:
            lev_note = "Distancia a liquidación pendiente de verificar: falta el precio de marca."
            msgs.append(("info", lev_note))
    return {"side": side, "has_stop": has_stop, "suggested_stop": stop_sug, "stop_reason": why, "messages": msgs,
            "liq_note": lev_note, "stop_coverage": coverage}


STOP_TYPES = {"STOP_MARKET", "STOP", "TRAILING_STOP_MARKET"}
TP_TYPES = {"TAKE_PROFIT_MARKET", "TAKE_PROFIT"}


def position_lines(pos: dict | None, open_orders: list[dict]) -> list[dict]:
    """Líneas para la gráfica de TU posición real: entrada, stops, objetivos y liquidación (solo lectura)."""
    if not pos or not pos.get("amt"):
        return []
    side = 1 if pos["amt"] > 0 else -1
    close_side = "SELL" if side > 0 else "BUY"
    position_side = pos.get("positionSide") or ("LONG" if side > 0 else "SHORT")
    out = [{"kind": "entrada", "price": pos["entry"], "label": f"Tu entrada {'LONG' if side > 0 else 'SHORT'}"}]
    for o in open_orders:
        if o.get("side") != close_side or (o.get("positionSide") or "BOTH") not in ("BOTH", position_side):
            continue
        sp, px = float(o.get("stopPrice") or 0), float(o.get("price") or 0)
        t = o.get("type")
        if t in STOP_TYPES and sp > 0:
            loss = (sp / pos["entry"] - 1) * side * 100
            out.append({"kind": "stop", "price": sp, "label": f"Tu stop ({loss:+.2f}%)"})
        elif t in TP_TYPES and sp > 0:
            out.append({"kind": "objetivo", "price": sp, "label": "Tu objetivo"})
        elif t == "LIMIT" and px > 0 and (o.get("reduceOnly") or o.get("closePosition")) and (px - pos["entry"]) * side > 0:
            out.append({"kind": "objetivo", "price": px, "label": "Tu objetivo (límite)"})
    if pos.get("liq"):
        out.append({"kind": "liquidacion", "price": pos["liq"], "label": "Liquidación"})
    return out
