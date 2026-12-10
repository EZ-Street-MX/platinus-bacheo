"""Detectores de microestructura que solo existen en vivo (libro, liquidaciones, OI, funding, operaciones grandes).

Su histórico gratuito no existe completo, por eso se graban desde que el sistema funciona y se validan después.
"""
from __future__ import annotations

from .book import LiquidityTracker, OrderBook
from .features import Evidence, _clip01


def book_evidence(book: OrderBook, weight: float) -> list[Evidence]:
    out: list[Evidence] = []
    if weight <= 0 or not book.synced:
        return out
    near = book.imbalance(0.001)   # ±0.1 %
    wide = book.imbalance(0.005)   # ±0.5 %
    imb = 0.6 * near + 0.4 * wide
    if abs(imb) > 0.15:
        d = 1 if imb > 0 else -1
        out.append(Evidence("desequilibrio_libro", d, _clip01((abs(imb) - 0.15) / 0.5), "anticipa",
                            f"Libro desequilibrado: {abs(imb) * 100:.0f}% más liquidez del lado "
                            f"{'comprador' if d > 0 else 'vendedor'} cerca del precio (puede retirarse; señal débil).", weight))
    return out


def wall_evidence(tracker: LiquidityTracker, mid: float, atr_px: float, now_ms: int, weight: float) -> list[Evidence]:
    out: list[Evidence] = []
    if weight <= 0 or mid != mid or atr_px <= 0:
        return out
    for w in tracker.walls.values():
        dist = abs(w.price - mid)
        if dist <= 2 * atr_px and (now_ms - w.first_ms) > 10_000:
            d = 1 if w.side == "bid" else -1
            out.append(Evidence("muro", d, _clip01(1 - dist / (2 * atr_px)) * 0.7, "contexto",
                                f"Muro {'comprador' if d > 0 else 'vendedor'} de ${w.price * w.qty / 1e6:.1f} M en "
                                f"{w.price:,.0f} (actúa como {'soporte' if d > 0 else 'resistencia'} mientras siga ahí).",
                                weight * 0.6))
    recent = [e for e in tracker.events if now_ms - e["t"] < 60_000 and e.get("spoof_like")]
    if len(recent) >= 2:
        sides = {e["side"] for e in recent}
        out.append(Evidence("patron_spoofing", 0, _clip01(len(recent) / 5), "contexto",
                            f"{len(recent)} muros grandes ({'/'.join(sorted(sides))}) retirados en <30 s sin ser tocados: patrón "
                            "compatible con spoofing. No prueba manipulación; resta confianza al libro.", 0.0))
    return out


def trades_evidence(big_trades: list[dict], now_ms: int, window_ms: int, weight: float) -> list[Evidence]:
    out: list[Evidence] = []
    if weight <= 0:
        return out
    rec = [t for t in big_trades if now_ms - t["t"] <= window_ms]
    if len(rec) < 2:
        return out
    buy = sum(t["usd"] for t in rec if not t["sell"])
    sell = sum(t["usd"] for t in rec if t["sell"])
    tot = buy + sell
    r = (buy - sell) / tot
    if abs(r) > 0.3:
        d = 1 if r > 0 else -1
        out.append(Evidence("ordenes_grandes", d, _clip01(abs(r)) * _clip01(len(rec) / 6), "anticipa",
                            f"{len(rec)} operaciones grandes en {window_ms // 1000}s, {abs(r) * 100:.0f}% netas "
                            f"{'compradoras' if d > 0 else 'vendedoras'} (${tot / 1e6:.1f} M).", weight))
    return out


def liquidation_evidence(liqs: list[dict], now_ms: int, window_ms: int, cascade_usd: float, weight: float) -> list[Evidence]:
    """Orden de liquidación SELL = posición larga liquidada (venta forzada) => presión bajista."""
    out: list[Evidence] = []
    if weight <= 0:
        return out
    rec = [x for x in liqs if now_ms - x["t"] <= window_ms]
    longs = sum(x["usd"] for x in rec if x["side"] == "SELL")
    shorts = sum(x["usd"] for x in rec if x["side"] == "BUY")
    for usd, d, who in ((longs, -1, "largos"), (shorts, 1, "cortos")):
        if usd >= cascade_usd:
            out.append(Evidence("cascada_liquidaciones", d, _clip01(usd / (3 * cascade_usd)), "confirma",
                                f"Cascada de liquidaciones de {who}: ${usd / 1e6:.1f} M en {window_ms // 1000}s "
                                f"(movimiento {'bajista' if d < 0 else 'alcista'} ya en curso; puede agotarse al terminar).", weight))
        elif usd >= cascade_usd / 4:
            out.append(Evidence("liquidaciones", d, _clip01(usd / cascade_usd) * 0.5, "confirma",
                                f"Liquidaciones de {who}: ${usd / 1e6:.2f} M en {window_ms // 1000}s.", weight * 0.5))
    return out


def oi_evidence(oi: list[tuple[int, float]], price_chg: float, now_ms: int, window_ms: int, weight: float) -> list[Evidence]:
    """Interpretación estándar de OI vs precio. price_chg = cambio relativo del precio en la ventana."""
    out: list[Evidence] = []
    if weight <= 0 or len(oi) < 2:
        return out
    past = [v for t, v in oi if now_ms - t >= window_ms]
    if not past:
        return out
    chg = (oi[-1][1] - past[-1]) / past[-1]
    if abs(chg) < 0.003:
        return out
    up_p = price_chg > 0
    if chg > 0:
        d = 1 if up_p else -1
        txt = ("Open Interest sube con el precio: entran largos nuevos (respalda la subida)." if up_p else
               "Open Interest sube mientras el precio baja: entran cortos nuevos (respalda la caída; riesgo de squeeze si gira).")
    else:
        d = 0
        txt = ("Open Interest baja con precio al alza: cierre de cortos (subida menos sólida)." if up_p else
               "Open Interest baja con precio a la baja: cierre/liquidación de largos (caída por desapalancamiento).")
    out.append(Evidence("open_interest", d, _clip01(abs(chg) / 0.02), "contexto",
                        f"OI {chg * 100:+.2f}% en {window_ms // 60000} min. {txt}", weight))
    return out


def funding_evidence(funding: float | None, weight: float) -> list[Evidence]:
    if funding is None or weight <= 0 or abs(funding) < 0.0003:
        return []
    d = -1 if funding > 0 else 1
    return [Evidence("funding_extremo", d, _clip01((abs(funding) - 0.0003) / 0.0007), "contexto",
                     f"Funding {funding * 100:.3f}%: mercado muy {'apalancado en largos' if funding > 0 else 'apalancado en cortos'}; "
                     "riesgo de movimiento en contra por liquidaciones.", weight)]
