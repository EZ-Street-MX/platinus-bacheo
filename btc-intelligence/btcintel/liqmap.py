"""Mapa ESTIMADO de liquidaciones, imanes de liquidez e icebergs. API pura (no toca Engine).

TODO lo de este módulo es ESTIMACIÓN, no dato medido: Binance no publica posiciones individuales.
Supuestos del mapa:
 1. Un aumento de open interest (OI, en BTC) entre dos muestras consecutivas es posición NUEVA.
 2. Su lado se infiere del delta agresor (compra − venta) de las operaciones entre ambas muestras:
    delta > 0 => longs nuevos; delta < 0 => shorts nuevos. Sin operaciones en la ventana o delta 0 => se ignora.
 3. Precio de entrada = VWAP de esas operaciones. El tamaño es USD = ΔOI · VWAP.
 4. Reparto por apalancamiento con pesos configurables (LEV_WEIGHTS, supuesto, no medido) y margen AISLADO:
    precio = risk.liquidation_price(entrada, lado, L, MMR_BTC).
 5. Se elimina lo ya CRUZADO: si después de abrirse el precio tocó el nivel, esa posición ya se liquidó.
 6. Se resta lo liquidado realmente (liquidaciones recibidas) cerca de ese precio y lado (Binance subestima cascadas).
 7. No se modelan cierres de posición (disminuciones de OI) ni márgenes cruzados: sobrestima lo viejo.
Causal: solo usa datos con t <= now.
Imanes: "el precio tiende a buscar liquidez" es una HIPÓTESIS NO validada; la evidencia lleva peso 0.
Icebergs: precios donde se ejecuta mucho más volumen que el mostrado y el nivel se repone varias veces.
"""
from __future__ import annotations

import bisect
import math

from .features import Evidence
from .risk import MMR_BTC, liquidation_price

LEV_WEIGHTS = {5: 0.15, 10: 0.30, 25: 0.30, 50: 0.15, 100: 0.10}
BIN_FRAC = 0.0005


def _liq_side(side) -> int:
    """+1 = largo liquidado. Binance: orden forzada SELL = largo liquidado; también acepta 'long'/'short'."""
    s = str(side).lower()
    return 1 if s in ("sell", "long", "l", "-1") or s == "-1" else -1


def estimate_map(oi, trades, liqs=(), price: float | None = None, now: int | None = None,
                 weights: dict | None = None, mmr: float = MMR_BTC, bin_frac: float = BIN_FRAC,
                 max_dist_pct: float = 0.30) -> dict:
    """oi: [(t, oi_btc)]; trades: [(t, price, qty_btc, is_sell)]; liqs: [(t, side, price, qty)] o dicts del Engine.
    Devuelve {"estimado": True, "bins": [{"price","long_usd","short_usd"}], ...} ordenado por precio."""
    w = weights or LEV_WEIGHTS
    tw = sum(w.values()) or 1.0
    oi = sorted((t, v) for t, v in oi if now is None or t <= now)
    tr = sorted((t, p, q, bool(s)) for t, p, q, s in trades if now is None or t <= now)
    if now is None:
        now = max([t for t, *_ in tr] + [t for t, _ in oi] + [0])
    tt = [x[0] for x in tr]
    # mínimos/máximos de precio posteriores a cada índice (sufijos) para saber qué se cruzó
    n = len(tr)
    sufmin, sufmax = [math.inf] * (n + 1), [-math.inf] * (n + 1)
    for i in range(n - 1, -1, -1):
        sufmin[i], sufmax[i] = min(sufmin[i + 1], tr[i][1]), max(sufmax[i + 1], tr[i][1])
    ref = price if price else (tr[-1][1] if tr else 0.0)
    step = ref * bin_frac if ref else 0.0
    longs: dict[int, float] = {}
    shorts: dict[int, float] = {}
    if step <= 0:
        return {"estimado": True, "bins": [], "price": ref, "bin_usd": 0.0, "now": now}

    for (t0, o0), (t1, o1) in zip(oi, oi[1:]):
        d = o1 - o0
        if d <= 0:
            continue
        a, b = bisect.bisect_right(tt, t0), bisect.bisect_right(tt, t1)
        win = tr[a:b]
        qty = sum(x[2] for x in win)
        if qty <= 0:
            continue
        delta = sum(-x[2] if x[3] else x[2] for x in win)
        if delta == 0:
            continue
        vwap = sum(x[1] * x[2] for x in win) / qty
        side = 1 if delta > 0 else -1
        for lev, wt in w.items():
            usd = d * vwap * wt / tw
            lp = liquidation_price(vwap, side, lev, mmr)
            if not math.isfinite(lp) or lp <= 0 or abs(lp / ref - 1) > max_dist_pct:
                continue
            if side > 0 and sufmin[b] <= lp:      # el precio ya llegó abajo: liquidado
                continue
            if side < 0 and sufmax[b] >= lp:
                continue
            k = int(round(lp / step))
            tgt = longs if side > 0 else shorts
            tgt[k] = tgt.get(k, 0.0) + usd

    # restar liquidaciones reales (lado, precio cercano), repartiendo hacia bins vecinos
    for x in liqs:
        if isinstance(x, dict):
            t, s, p, q = x["t"], x["side"], x["price"], x["qty"]
        else:
            t, s, p, q = x[:4]
        if t > now:
            continue
        tgt = longs if _liq_side(s) > 0 else shorts
        rem, k0 = p * q, int(round(p / step))
        for k in (k0, k0 - 1, k0 + 1, k0 - 2, k0 + 2):
            if rem <= 0:
                break
            take = min(tgt.get(k, 0.0), rem)
            if take > 0:
                tgt[k] -= take
                rem -= take
    bins = []
    for k in sorted(set(longs) | set(shorts)):
        lu, su = longs.get(k, 0.0), shorts.get(k, 0.0)
        if lu > 1e-9 or su > 1e-9:
            bins.append({"price": round(k * step, 2), "long_usd": lu, "short_usd": su})
    return {"estimado": True, "bins": bins, "price": ref, "bin_usd": step, "now": now,
            "nota": "ESTIMACIÓN a partir de OI y delta; no son posiciones reales"}


def magnets(m: dict, price: float, n: int = 1, gap_bins: int = 2) -> dict:
    """Clusters (bins vecinos, separación ≤ gap_bins) más grandes arriba y abajo: {"up": [...], "down": [...]}.
    Cada cluster: {price (centro ponderado), usd, dist_pct}. Estimado."""
    step = m.get("bin_usd") or 0.0
    bins = [(b["price"], b["long_usd"] + b["short_usd"]) for b in m.get("bins", [])]
    clusters, cur = [], []
    for p, u in bins:
        if cur and step and (p - cur[-1][0]) / step > gap_bins:
            clusters.append(cur)
            cur = []
        cur.append((p, u))
    if cur:
        clusters.append(cur)
    out = {"up": [], "down": [], "estimado": True}
    for c in clusters:
        usd = sum(u for _, u in c)
        if usd <= 0:
            continue
        cp = sum(p * u for p, u in c) / usd
        d = cp / price - 1
        out["up" if d > 0 else "down"].append({"price": round(cp, 2), "usd": usd, "dist_pct": d * 100})
    for k in ("up", "down"):
        out[k] = sorted(out[k], key=lambda x: -x["usd"])[:n]
    return out


def magnet_evidence(m: dict, price: float, near_pct: float = 0.5, min_usd: float = 5e6) -> list[Evidence]:
    """Contexto (peso 0): cluster estimado de liquidaciones a ≤ near_pct %. Hipótesis NO validada."""
    mg = magnets(m, price)
    out = []
    for k, lab in (("up", "arriba"), ("down", "abajo")):
        for c in mg[k]:
            if c["usd"] >= min_usd and abs(c["dist_pct"]) <= near_pct:
                out.append(Evidence("liq_cluster_cerca", 0, min(1.0, c["usd"] / (4 * min_usd)), "contexto",
                                    f"Cluster ESTIMADO de liquidaciones {lab} a {abs(c['dist_pct']):.2f}% "
                                    f"(~{c['usd'] / 1e6:.1f} M USD). El precio tiende a buscar liquidez: hipótesis no validada.",
                                    weight=0.0))
    return out


def icebergs(trades, book, now: int | None = None, tick: float = 0.1, min_usd: float = 500_000,
             ratio: float = 3.0, min_refills: int = 3) -> list[dict]:
    """Absorción oculta. trades: [(t, price, qty_btc, is_sell)]; book: OrderBook o lista de OrderBook (snapshots).
    Por precio: ejecutado (un solo lado agresor) ≥ ratio × mostrado (máx. visible en el libro) y el nivel se repone
    refills = ceil(ejecutado/mostrado) − 1 ≥ min_refills. side: "buy" = comprador oculto absorbiendo ventas.
    Devuelve [{price, side, executed_usd, shown_usd, refills}]."""
    books = book if isinstance(book, (list, tuple)) else [book]
    agg: dict[tuple[float, bool], float] = {}
    for t, p, q, s in trades:
        if now is not None and t > now:
            continue
        key = (round(round(p / tick) * tick, 8), bool(s))
        agg[key] = agg.get(key, 0.0) + q
    out = []
    for (p, is_sell), qty in agg.items():
        shown = 0.0
        for bk in books:
            shown = max(shown, (bk.bids if is_sell else bk.asks).get(p, 0.0))
        if shown <= 0 or qty < ratio * shown:
            continue
        refills = math.ceil(qty / shown - 1e-9) - 1
        if refills < min_refills or qty * p < min_usd:
            continue
        out.append({"price": p, "side": "buy" if is_sell else "sell", "executed_usd": qty * p,
                    "shown_usd": shown * p, "refills": refills})
    return sorted(out, key=lambda e: -e["executed_usd"])
