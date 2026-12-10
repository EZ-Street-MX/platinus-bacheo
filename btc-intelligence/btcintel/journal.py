# ruff: noqa: E501
"""Diario automático de operaciones (solo lectura): round-trips, estadísticas, errores típicos y tamaño por riesgo.

Entrada: trades (userTrades normalizados por account.py: t, side, price, qty, pnl, fee, fee_asset; también acepta las
claves crudas de Binance time/realizedPnl/commission) e income (t, type, amount). No envía órdenes ni inventa datos:
con n < MIN_N operaciones las estadísticas se marcan como "muestra pequeña".
PnL neto = realizedPnl − comisiones + funding (FUNDING_FEE del income dentro de la vida de la operación).
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import UTC, datetime

from . import risk

MIN_N = 20
EPS = 1e-9
USD_ASSETS = {"", "USDT", "USDC", "BUSD"}
REVENGE_WINDOW_MS = 30 * 60_000
BURST_N, BURST_MS = 5, 3_600_000          # 5 operaciones en 1 hora
DAY_N, DAY_MS = 12, 86_400_000            # 12 operaciones en 24 horas
HIGH_LEV = 10.0


def _norm_trade(t: dict) -> dict:
    return {"t": int(t.get("t", t.get("time", 0))), "side": str(t["side"]).upper(), "price": float(t["price"]),
            "qty": float(t["qty"]), "pnl": float(t.get("pnl", t.get("realizedPnl", 0)) or 0),
            "fee": float(t.get("fee", t.get("commission", 0)) or 0),
            "fee_asset": t.get("fee_asset", t.get("commissionAsset", "")) or ""}


def _norm_income(x: dict) -> dict:
    return {"t": int(x.get("t", x.get("time", 0))), "type": x.get("type", x.get("incomeType", "")),
            "amount": float(x.get("amount", x.get("income", 0)) or 0)}


def _has_stop(orders: list[dict], side: int) -> float | None:
    """Precio del stop que cierra una posición de lado `side` (1 largo, -1 corto), o None."""
    close = "SELL" if side > 0 else "BUY"
    best = None
    for o in orders or []:
        sp = float(o.get("stopPrice") or 0)
        if o.get("type") in risk.STOP_TYPES and o.get("side") == close and sp > 0:
            best = sp if best is None else best
    return best


def build_trips(trades: list[dict], income: list[dict] | None = None,
                order_snapshots: list[dict] | None = None) -> list[dict]:
    """Round-trips cerrados. Maneja parciales, promedios y cambio de sentido (el excedente abre otra operación).

    order_snapshots (opcional): [{"t": ms, "orders": [open_orders]}]; permite saber si había stop y calcular R.
    """
    fills = sorted((_norm_trade(t) for t in trades), key=lambda f: f["t"])
    inc = [_norm_income(x) for x in income or []]
    snaps = sorted(order_snapshots or [], key=lambda s: s["t"])
    trips: list[dict] = []
    pos, cur = 0.0, None

    def new(f, side):
        return {"side": side, "open_t": f["t"], "in_q": 0.0, "in_v": 0.0, "out_q": 0.0, "out_v": 0.0,
                "pnl": 0.0, "fees": 0.0, "max_qty": 0.0, "fills": 0, "fee_foreign": False}

    for f in fills:
        sgn = 1 if f["side"] == "BUY" else -1
        q = f["qty"]
        if q <= 0:
            continue
        fee_usd = f["fee"] if f["fee_asset"] in USD_ASSETS else 0.0
        foreign = f["fee_asset"] not in USD_ASSETS and f["fee"] > 0
        while q > EPS:
            if abs(pos) <= EPS:
                pos, cur = 0.0, new(f, sgn)
            part = q if sgn == cur["side"] else min(q, abs(pos))
            share = part / f["qty"]
            cur["fees"] += fee_usd * share
            cur["fee_foreign"] |= foreign
            cur["fills"] += 1
            if sgn == cur["side"]:
                cur["in_q"] += part
                cur["in_v"] += part * f["price"]
                pos += sgn * part
                cur["max_qty"] = max(cur["max_qty"], abs(pos))
            else:
                cur["out_q"] += part
                cur["out_v"] += part * f["price"]
                cur["pnl"] += f["pnl"] * share
                pos += sgn * part
                if abs(pos) <= EPS:
                    cur["close_t"] = f["t"]
                    trips.append(cur)
                    cur, pos = None, 0.0
            q -= part
    out = []
    for c in trips:
        entry, exit_ = c["in_v"] / c["in_q"], c["out_v"] / c["out_q"]
        funding = sum(x["amount"] for x in inc if x["type"] == "FUNDING_FEE" and c["open_t"] <= x["t"] <= c["close_t"])
        net = c["pnl"] - c["fees"] + funding
        stop = None
        window = [s for s in snaps if c["open_t"] <= s["t"] <= c["close_t"]]
        if window:
            for s in window:
                stop = _has_stop(s.get("orders"), c["side"])
                if stop:
                    break
        risk_usdt = c["in_q"] * abs(entry - stop) if stop else None
        out.append({"side": "LONG" if c["side"] > 0 else "SHORT", "dir": c["side"], "open_t": c["open_t"],
                    "close_t": c["close_t"], "duration_min": round((c["close_t"] - c["open_t"]) / 60000, 1),
                    "entry": round(entry, 2), "exit": round(exit_, 2), "qty": round(c["in_q"], 6),
                    "max_qty": c["max_qty"], "gross_pnl": round(c["pnl"], 4), "fees": round(c["fees"], 4),
                    "funding": round(funding, 4), "net_pnl": round(net, 4),
                    "had_stop": (stop is not None) if window else None, "stop": stop,
                    "r": round(net / risk_usdt, 2) if risk_usdt and risk_usdt > 0 else None,
                    "fee_foreign": c["fee_foreign"]})
    return out


def _side_of(v) -> int:
    if isinstance(v, (int, float)):
        return 1 if v > 0 else -1 if v < 0 else 0
    s = str(v).upper()
    return 1 if s in ("LONG", "BUY", "ALCISTA") else -1 if s in ("SHORT", "SELL", "BAJISTA") else 0


def _split_advice(trips: list[dict], advice: list[dict] | None) -> dict | None:
    """Compara PnL a favor vs en contra de la última recomendación vigente al abrir la operación."""
    if not advice:
        return None
    rows = sorted(advice, key=lambda a: a["open_t"])
    fav, con = [], []
    for t in trips:
        cands = [a for a in rows if a["open_t"] <= t["open_t"] and (a.get("close_t") is None or t["open_t"] < a["close_t"])]
        if not cands or not _side_of(cands[-1]["side"]):
            continue
        (fav if _side_of(cands[-1]["side"]) == t["dir"] else con).append(t["net_pnl"])

    def agg(v):
        return {"n": len(v), "pnl": round(sum(v), 2), "media": round(sum(v) / len(v), 2) if v else None,
                "pct_ganadoras": round(100 * sum(1 for x in v if x > 0) / len(v), 1) if v else None,
                "muestra_pequena": len(v) < MIN_N}
    return {"a_favor": agg(fav), "en_contra": agg(con)}


def stats(trips: list[dict], advice: list[dict] | None = None) -> dict:
    n = len(trips)
    if not n:
        return {"n": 0, "muestra_pequena": True, "nota": "Aún no hay operaciones cerradas."}
    pn = [t["net_pnl"] for t in trips]
    wins, loss = [x for x in pn if x > 0], [x for x in pn if x < 0]
    gp, gl = sum(wins), -sum(loss)
    pf = gp / gl if gl > 0 else None
    best_w = best_l = run_w = run_l = 0
    for x in pn:
        run_w = run_w + 1 if x > 0 else 0
        run_l = run_l + 1 if x < 0 else 0
        best_w, best_l = max(best_w, run_w), max(best_l, run_l)
    cur = 0
    for x in reversed(pn):
        if x > 0 and cur >= 0:
            cur += 1
        elif x < 0 and cur <= 0:
            cur -= 1
        else:
            break
    by_h, by_d = defaultdict(lambda: [0, 0.0]), defaultdict(lambda: [0, 0.0])
    for t in trips:
        d = datetime.fromtimestamp(t["close_t"] / 1000, UTC)
        by_h[d.hour][0] += 1
        by_h[d.hour][1] += t["net_pnl"]
        by_d[d.weekday()][0] += 1
        by_d[d.weekday()][1] += t["net_pnl"]
    small = n < MIN_N
    return {"n": n, "muestra_pequena": small,
            "nota": f"Muestra pequeña ({n} < {MIN_N} operaciones): no saques conclusiones todavía." if small else "",
            "pnl_neto": round(sum(pn), 2), "pct_ganadoras": round(100 * len(wins) / n, 1),
            "ganancia_media": round(gp / len(wins), 2) if wins else None,
            "perdida_media": round(-gl / len(loss), 2) if loss else None,
            "factor_beneficio": round(pf, 2) if pf is not None else None,
            "mejor_racha_ganadoras": best_w, "peor_racha_perdedoras": best_l, "racha_actual": cur,
            "pnl_por_hora_utc": {h: {"n": v[0], "pnl": round(v[1], 2)} for h, v in sorted(by_h.items())},
            "pnl_por_dia_semana": {d: {"n": v[0], "pnl": round(v[1], 2)} for d, v in sorted(by_d.items())},   # 0 = lunes
            "vs_asistente": _split_advice(trips, advice)}


def mistakes(trips: list[dict], balance: float | None = None) -> list[dict]:
    """Errores detectables con consejos simples. Cada ítem: {tipo, nivel, texto}."""
    out: list[dict] = []
    if not trips:
        return out
    ts = sorted(trips, key=lambda t: t["open_t"])
    known = [t for t in ts if t["had_stop"] is not None]
    nostop = [t for t in known if not t["had_stop"]]
    if nostop:
        out.append({"tipo": "sin_stop", "nivel": "peligro",
                    "texto": f"{len(nostop)} de {len(known)} operaciones no tenían stop loss. Un stop limita lo que puedes perder: ponlo siempre al entrar."})
    rev = [b for a, b in zip(ts, ts[1:], strict=False) if a["net_pnl"] < 0 and 0 <= b["open_t"] - a["close_t"] <= REVENGE_WINDOW_MS]
    if rev:
        rl = sum(1 for b in rev if b["net_pnl"] < 0)
        out.append({"tipo": "revancha", "nivel": "riesgo",
                    "texto": f"{len(rev)} veces abriste otra operación en menos de 30 min tras una pérdida (revancha); {rl} salieron en pérdida. "
                             "Tras perder, para un rato: operar con enojo suele costar más."})
    opens = [t["open_t"] for t in ts]
    burst = any(opens[i + BURST_N - 1] - opens[i] <= BURST_MS for i in range(len(opens) - BURST_N + 1))
    day = any(opens[i + DAY_N - 1] - opens[i] <= DAY_MS for i in range(len(opens) - DAY_N + 1))
    if burst or day:
        out.append({"tipo": "sobreoperar", "nivel": "riesgo",
                    "texto": "Abriste muchas operaciones en poco tiempo. Más operaciones = más comisiones y más errores; elige solo las mejores."})
    if balance and balance > 0:
        hi = [t for t in ts if t["max_qty"] * t["entry"] / balance > HIGH_LEV]
        if hi:
            out.append({"tipo": "apalancamiento_alto", "nivel": "peligro",
                        "texto": f"{len(hi)} operaciones usaron más de ×{HIGH_LEV:g} (estimado con tu saldo actual). "
                                 "Para empezar usa ×3 a ×5 y deja que el stop decida cuánto pierdes."})
    fees, gross = sum(t["fees"] for t in ts), sum(t["gross_pnl"] for t in ts)
    if fees > 0 and gross > 0 and fees / gross > 0.3:
        out.append({"tipo": "comisiones", "nivel": "riesgo",
                    "texto": f"Las comisiones ({fees:.2f} USDT) se comieron el {fees / gross * 100:.0f}% de tu ganancia bruta. "
                             "Opera menos veces y usa órdenes límite (comisión menor)."})
    w = [t["duration_min"] for t in ts if t["net_pnl"] > 0]
    lo = [t["duration_min"] for t in ts if t["net_pnl"] < 0]
    if len(w) >= 5 and len(lo) >= 5 and sum(lo) / len(lo) > 2 * sum(w) / len(w):
        out.append({"tipo": "perdidas_largas", "nivel": "riesgo",
                    "texto": f"Mantienes las pérdidas ~{sum(lo) / len(lo):.0f} min y las ganancias solo ~{sum(w) / len(w):.0f} min. "
                             "Corta rápido lo que sale mal y deja correr lo que sale bien."})
    if any(t["fee_foreign"] for t in ts):
        out.append({"tipo": "comision_otra_moneda", "nivel": "info",
                    "texto": "Algunas comisiones se pagaron en BNB u otra moneda y no se descontaron del PnL neto."})
    if len(ts) < MIN_N:
        out.append({"tipo": "muestra", "nivel": "info", "texto": f"Muestra pequeña ({len(ts)} operaciones): tómalo como pista, no como veredicto."})
    return out


def size_by_risk(balance: float, risk_pct: float = 1.0, entry: float = 0.0, stop: float = 0.0, fee_bps: float = 4.0,
                 slip_bps: float = 1.0, max_leverage: float = float(risk.REC_CAP), qty_step: float = 0.001) -> dict:
    """Tamaño para perder como máximo risk_pct % del saldo si salta el stop (incluye comisiones y deslizamiento).

    Pérdida = notional·|entry−stop|/entry + notional·2·(fee+slip)/1e4 (igual que risk.evaluate).
    Si hace falta más apalancamiento que max_leverage, se reduce el tamaño (y el riesgo real queda por debajo).
    """
    if not all(math.isfinite(float(x)) for x in (balance, entry, stop)) or balance <= 0 or entry <= 0 or stop <= 0 or entry == stop:
        return {"ok": False, "warnings": ["Datos inválidos: saldo, entrada y stop deben ser positivos y distintos."]}
    side = 1 if stop < entry else -1
    d = abs(entry - stop) / entry
    per_usd = d + 2 * (fee_bps + slip_bps) / 1e4
    budget = balance * risk_pct / 100
    notional = budget / per_usd
    warns, capped = [], False
    if notional > balance * max_leverage:
        notional, capped = balance * max_leverage, True
        warns.append(f"Para arriesgar {risk_pct:g}% haría falta más de ×{max_leverage:g}; se limitó el tamaño (arriesgas menos).")
    qty = math.floor(notional / entry / qty_step + EPS) * qty_step
    qty = round(qty, 8)
    notional = qty * entry
    loss = notional * per_usd
    lev_need = notional / balance
    lev = max(1, math.ceil(lev_need - 1e-9))
    margin = notional / lev
    liq = risk.liquidation_price(entry, side, lev)
    if qty <= 0:
        warns.append("Con ese saldo y stop no alcanza ni la cantidad mínima.")
    elif (side > 0 and liq >= stop) or (side < 0 and liq <= stop):
        warns.append(f"Con ×{lev} te liquidan ({liq:,.0f}) antes del stop: usa un stop más cercano o menos riesgo.")
    return {"ok": qty > 0, "side": side, "qty": qty, "notional": round(notional, 2), "margin": round(margin, 2),
            "leverage": lev, "leverage_exact": round(lev_need, 2), "loss_usdt": round(loss, 2),
            "loss_pct": round(loss / balance * 100, 3), "risk_pct": risk_pct, "capped": capped,
            "liq": round(liq, 1) if math.isfinite(liq) else None, "warnings": warns}


def journal(trades: list[dict], income: list[dict] | None = None, order_snapshots: list[dict] | None = None,
            advice: list[dict] | None = None, balance: float | None = None) -> dict:
    trips = build_trips(trades, income, order_snapshots)
    return {"trips": trips, "stats": stats(trips, advice), "mistakes": mistakes(trips, balance)}


# ---------------------------------------------------------------- registro de decisiones (track record)
DEC_EXPIRA_MS = 72 * 3_600_000
DEC_SCHEMA = """CREATE TABLE IF NOT EXISTS decisions(id INTEGER PRIMARY KEY AUTOINCREMENT, desde_ms INTEGER UNIQUE, dir INTEGER,
    entry REAL, stop REAL, tp1 REAL, tp2 REAL, status TEXT, result TEXT, r REAL, mfe_r REAL, mae_r REAL, tp1_t INTEGER,
    result_t INTEGER)"""


def dec_ensure(db) -> None:
    db.execute(DEC_SCHEMA)


def dec_record(db, dec: dict) -> bool:
    """Guarda la decisión vigente (LONG/SHORT con setup) una sola vez por desde_ms. Devuelve True si insertó."""
    su = (dec or {}).get("setup")
    if dec.get("accion") not in ("LONG", "SHORT") or not su or not dec.get("desde_ms"):
        return False
    dec_ensure(db)
    d = 1 if dec["accion"] == "LONG" else -1
    entry = su.get("entry") or dec.get("precio_desde")
    if not entry or not su.get("stop") or not su.get("tp1") or abs(entry - su["stop"]) <= 0:
        return False
    cur = db.execute("INSERT OR IGNORE INTO decisions(desde_ms, dir, entry, stop, tp1, tp2, status) VALUES(?,?,?,?,?,?,'abierta')",
                     (int(dec["desde_ms"]), d, float(entry), float(su["stop"]), float(su["tp1"]),
                      float(su["tp2"]) if su.get("tp2") else None))
    db.commit()
    return cur.rowcount > 0


def dec_resolve_row(row: dict, a: dict, now: int) -> dict:
    """Resuelve una decisión con velas (arrays t,h,l,c). Conservador: si en una vela caben stop y objetivo, gana el stop.
    result: stop | tp1 | tp2 | expiro | None (abierta). r en múltiplos del riesgo (entrada-stop)."""
    d, e, s, t1, t2 = row["dir"], row["entry"], row["stop"], row["tp1"], row["tp2"]
    risk_ = abs(e - s)
    mfe = mae = 0.0
    tp1_t = None
    res = rt = r = None
    last_c = None
    for t, h, lo, c in zip(a["t"], a["h"], a["l"], a["c"], strict=False):
        if t < row["desde_ms"]:           # solo velas que abren desde la entrada
            continue
        fav, adv = (h - e, e - lo) if d > 0 else (e - lo, h - e)
        mfe, mae = max(mfe, fav / risk_), max(mae, adv / risk_)
        last_c = c
        hit_stop = d * (lo if d > 0 else h) - d * s <= 0
        hit1 = d * ((h if d > 0 else lo) - t1) >= 0
        hit2 = t2 is not None and d * ((h if d > 0 else lo) - t2) >= 0
        if hit_stop:
            res, rt = ("tp1", int(t)) if tp1_t else ("stop", int(t))
            r = abs(t1 - e) / risk_ if tp1_t else -1.0
            break
        if hit1 and tp1_t is None:
            tp1_t = int(t)
        if t2 is None and tp1_t is not None:
            res, rt, r = "tp1", tp1_t, abs(t1 - e) / risk_
            break
        if hit2:
            res, rt, r = "tp2", int(t), abs(t2 - e) / risk_
            break
        if t - row["desde_ms"] >= DEC_EXPIRA_MS:
            break
    if res is None and now - row["desde_ms"] >= DEC_EXPIRA_MS:
        res, rt = ("tp1", tp1_t) if tp1_t else ("expiro", now)
        r = abs(t1 - e) / risk_ if tp1_t else (d * (last_c - e) / risk_ if last_c is not None else 0.0)
    return {"status": "abierta" if res is None else "cerrada", "result": res, "r": None if r is None else round(r, 2),
            "mfe_r": round(mfe, 2), "mae_r": round(mae, 2), "tp1_t": tp1_t, "result_t": rt}


def dec_resolve(db, a1: dict, a15: dict, now: int) -> int:
    dec_ensure(db)
    cols = ["id", "desde_ms", "dir", "entry", "stop", "tp1", "tp2"]
    n = 0
    for vals in db.execute(f"SELECT {','.join(cols)} FROM decisions WHERE status='abierta'").fetchall():
        row = dict(zip(cols, vals, strict=True))
        a = a1 if len(a1["t"]) and a1["t"][0] <= row["desde_ms"] else a15
        r = dec_resolve_row(row, a, now)
        db.execute("UPDATE decisions SET status=?, result=?, r=?, mfe_r=?, mae_r=?, tp1_t=?, result_t=? WHERE id=?",
                   (r["status"], r["result"], r["r"], r["mfe_r"], r["mae_r"], r["tp1_t"], r["result_t"], row["id"]))
        n += 1
    db.commit()
    return n


def track_record(db, limit: int = 20) -> dict:
    """Conteos reales de decisiones cerradas. Con n < 30 no se publica % ni R esperado."""
    dec_ensure(db)
    cols = ["id", "desde_ms", "dir", "entry", "stop", "tp1", "tp2", "status", "result", "r", "mfe_r", "mae_r", "result_t"]
    rows = [dict(zip(cols, v, strict=True)) for v in db.execute(f"SELECT {','.join(cols)} FROM decisions ORDER BY desde_ms DESC")]
    closed = [x for x in rows if x["status"] == "cerrada"]
    n = len(closed)
    cnt = {k: sum(1 for x in closed if x["result"] == k) for k in ("tp1", "tp2", "stop", "expiro")}
    ok = n >= MIN_DEC_N
    wins = cnt["tp1"] + cnt["tp2"]
    rs = [x["r"] for x in closed if x["r"] is not None]
    return {"n": n, "abiertas": len(rows) - n, "conteos": cnt, "min_n": MIN_DEC_N, "muestra_suficiente": ok,
            "pct_tp": round(100 * wins / n, 1) if ok else None,
            "exp_r": round(sum(rs) / len(rs), 2) if ok and rs else None,
            "nota": None if ok else f"muestra insuficiente (n={n} < {MIN_DEC_N})",
            "ultimas": rows[:limit]}


MIN_DEC_N = 30
