"""Features de flujo de órdenes por vela (1m/5m/15m) que alimentan la predicción. Puro (numpy), sin E/S.

Cada feature: {"valor", "lado": +1/-1/0, "fuerza": 0..1, "real": bool, ...}. `fuerza` es un puntaje heurístico NO calibrado
(no es una probabilidad). Todos los umbrales son RELATIVOS (percentiles de la ventana reciente), nunca absolutos.
`real` = medido (aggTrades / klines con taker_buy / liquidaciones recibidas); `aprox=True` marca el delta aproximado
con taker_buy_volume de klines históricos (arnés de investigación) y entonces real=False.
Las liquidaciones REALES entran al score; las ESTIMADAS (liqmap) solo se informan en `liq_est` (lado 0, fuera del score).
Uso en decisiones/niveles solo con data/orderflow.json {"usar": true, "datos_reales": true} (ver `cargar_flag`).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

FLAG_PATH = Path(__file__).resolve().parent.parent / "data" / "orderflow.json"
PESOS = {"absorcion": 0.30, "divergencia": 0.20, "delta": 0.15, "stacked": 0.10, "big": 0.10, "oi": 0.10,
         "agotamiento": 0.05, "liq_real": 0.10}
TF_PESO = {"1m": 0.2, "5m": 0.35, "15m": 0.45}
MIN_FUERZA_RAZON = 0.3
UMBRAL_CONFIRMA = 0.35          # |score| mínimo para vetar/confirmar una entrada (con flag)


def cargar_flag(path: Path | None = None) -> bool:
    """True solo si el archivo trae "usar" y "datos_reales" verdaderos."""
    try:
        j = json.loads(Path(path or FLAG_PATH).read_text())
    except (OSError, ValueError):
        return False
    return bool(isinstance(j, dict) and j.get("usar") and j.get("datos_reales"))


def _feat(valor, lado: int, fuerza: float, real: bool, **kw) -> dict:
    return {"valor": valor, "lado": int(lado), "fuerza": round(float(min(1.0, max(0.0, fuerza))), 3), "real": bool(real), **kw}


def _delta(a: dict) -> np.ndarray:
    return 2.0 * a["bv"] - a["v"]


# ----------------------------------------------------------------------------- features
def absorcion(a: dict, fp: dict | None = None, real: bool = True, ventana: int = 120, k: int = 3) -> dict | None:
    """Absorción activa en las últimas k velas cerradas: volumen alto (>= P60) con |delta|/vol alto (>= P65) y poco rango por
    unidad de volumen (<= P35) sin avance en contra del lado agresor (cierre en la mitad favorable). delta<0 con precio sostenido =
    absorción COMPRADORA (+1); delta>0 con precio que no sube = VENDEDORA (-1). fp: {t: [[precio,buy,sell],...]} para ubicar
    el precio donde se absorbió (nivel con más volumen del lado agresor); sin él, el punto medio de la vela."""
    n = len(a["c"])
    if n < 20:
        return None
    w = slice(max(0, n - ventana), n - k)
    v, d = a["v"][w], _delta(a)[w]
    rng = (a["h"] - a["l"])[w]
    # "sin avance" = poco rango POR unidad de volumen (rango/vol <= P35): el volumen y el rango van juntos, un rango absoluto
    # pequeño con volumen alto casi nunca ocurre y haría el detector inservible.
    p_v, p_d, p_r = np.percentile(v, 60), np.percentile(np.abs(d) / np.maximum(v, 1e-12), 65), np.percentile(rng / np.maximum(v, 1e-12), 35)
    p_d95 = np.percentile(np.abs(d) / np.maximum(v, 1e-12), 95)
    best = None
    for i in range(n - k, n):
        vi = a["v"][i]
        if vi <= 0:
            continue
        di = 2.0 * a["bv"][i] - vi
        dp, r = abs(di) / vi, a["h"][i] - a["l"][i]
        if vi < p_v or dp < p_d or r / vi > p_r or di == 0:
            continue
        pos = (a["c"][i] - a["l"][i]) / r if r > 0 else 0.5          # 0 = cierra en el mínimo, 1 = en el máximo
        lado = 1 if di < 0 else -1
        if (lado > 0 and pos < 0.5) or (lado < 0 and pos > 0.5):
            continue                                                  # el precio sí cedió: no hay absorción
        f = 0.5 * min(1.0, dp / max(p_d95, 1e-12)) + 0.5 * min(1.0, vi / (2 * max(p_v, 1e-12)))
        if best is None or f > best[0]:
            best = (f, lado, i, di)
    if best is None:
        return _feat(0.0, 0, 0.0, real, precio=None)
    f, lado, i, di = best
    px = (a["h"][i] + a["l"][i]) / 2
    lv = (fp or {}).get(int(a["t"][i]))
    if lv:
        idx = 2 if lado > 0 else 1                                    # ventas agresivas (lado>0) o compras agresivas (lado<0)
        px = max(lv, key=lambda x: x[idx])[0]
    return _feat(round(float(di), 6), lado, f, real, precio=round(float(px), 2), t=int(a["t"][i]))


def divergencia(a: dict, real: bool = True, n: int = 20) -> dict | None:
    """Nuevo máximo (mínimo) del precio sin que el CVD de la ventana lo confirme: bajista (alcista)."""
    m = len(a["c"])
    if m < n + 2:
        return None
    d = _delta(a)[-(n + 1):]
    cvd = np.cumsum(d)
    h, l = a["h"][-(n + 1):], a["l"][-(n + 1):]
    tot = float(np.abs(d).sum()) or 1e-12
    if h[-1] >= h[:-1].max() and cvd[-1] < cvd[:-1].max():
        return _feat(round(float(cvd[-1] - cvd[:-1].max()), 6), -1, (cvd[:-1].max() - cvd[-1]) / tot * 2, real, tipo="bajista")
    if l[-1] <= l[:-1].min() and cvd[-1] > cvd[:-1].min():
        return _feat(round(float(cvd[-1] - cvd[:-1].min()), 6), 1, (cvd[-1] - cvd[:-1].min()) / tot * 2, real, tipo="alcista")
    return _feat(0.0, 0, 0.0, real, tipo=None)


def delta_pct(a: dict, real: bool = True, ventana: int = 120) -> dict | None:
    """Delta de la última vela cerrada como % de su volumen; la fuerza es su rango percentil entre |delta %| recientes."""
    n = len(a["c"])
    if n < 10 or a["v"][-1] <= 0:
        return None
    dp = _delta(a) / np.maximum(a["v"], 1e-12)
    w = np.abs(dp[-ventana:-1])
    rank = float((w < abs(dp[-1])).mean()) if len(w) else 0.0
    return _feat(round(float(dp[-1]) * 100, 2), 0 if dp[-1] == 0 else (1 if dp[-1] > 0 else -1), rank, real)


def agotamiento(a: dict, real: bool = True, n: int = 20) -> dict | None:
    """Precio en extremo de la ventana con delta de las últimas 3 velas decreciente: la presión se agota (contrario al extremo)."""
    m = len(a["c"])
    if m < n + 1:
        return None
    d = _delta(a)[-3:]
    h, l = a["h"][-n:], a["l"][-n:]
    if h[-1] >= h.max() and d[0] > 0 and d[0] > d[1] > d[2] and d[2] < 0.5 * d[0]:
        return _feat(round(float(d[2]), 6), -1, 1 - d[2] / d[0] if d[2] > 0 else 1.0, real, tipo="techo")
    if l[-1] <= l.min() and d[0] < 0 and d[0] < d[1] < d[2] and d[2] > 0.5 * d[0]:
        return _feat(round(float(d[2]), 6), 1, 1 - d[2] / d[0] if d[2] < 0 else 1.0, real, tipo="piso")
    return _feat(0.0, 0, 0.0, real, tipo=None)


def stacked(fp_bars: list[dict] | None, real: bool = True, ratio: float = 3.0, min_run: int = 3, k: int = 3) -> dict | None:
    """Desequilibrios apilados del footprint (diagonal: compra en p vs venta en p-1 nivel, y viceversa), >= min_run niveles
    seguidos en las últimas k velas. Compras apiladas = +1, ventas apiladas = -1. Sin footprint -> None."""
    if not fp_bars:
        return None
    best = None
    for b in fp_bars[-k:]:
        lv = sorted(b.get("levels") or [])
        if len(lv) < min_run + 1:
            continue
        med = float(np.median([x[1] + x[2] for x in lv])) or 1e-12
        for lado, f in ((1, lambda i, lv=lv, med=med: lv[i][1] >= ratio * max(lv[i - 1][2], 1e-12) and lv[i][1] >= med),
                        (-1, lambda i, lv=lv, med=med: lv[i - 1][2] >= ratio * max(lv[i][1], 1e-12) and lv[i - 1][2] >= med)):
            run = start = 0
            for i in range(1, len(lv)):
                if f(i):
                    run += 1
                    start = start if run > 1 else i
                    if run >= min_run and (best is None or run > best[0]):
                        best = (run, lado, lv[start][0], lv[i][0])
                else:
                    run = 0
    if best is None:
        return _feat(0, 0, 0.0, real)
    run, lado, p0, p1 = best
    return _feat(run, lado, (run - min_run + 1) / 3, real, precio=round((p0 + p1) / 2, 2))


def big_netos(big: list[dict], now_ms: int, ventana_ms: int, real: bool = True) -> dict | None:
    """Grandes operaciones (barridos) netas en la ventana: (compras - ventas) / total USD. big: dicts con t, usd, sell."""
    xs = [x for x in big or [] if now_ms - ventana_ms <= x["t"] <= now_ms]
    if not xs:
        return None
    b = sum(x["usd"] for x in xs if not x["sell"])
    s = sum(x["usd"] for x in xs if x["sell"])
    net = (b - s) / (b + s) if b + s else 0.0
    return _feat(round(net, 3), 0 if net == 0 else (1 if net > 0 else -1), abs(net) * min(1.0, len(xs) / 5), real, n=len(xs))


def oi_vs_precio(oi: list[tuple[int, float]], closes: np.ndarray, ventana_ms: int, now_ms: int, real: bool = True) -> dict | None:
    """ΔOI vs ΔPrecio en la ventana (significativo si supera 1 sigma de sus propias variaciones recientes).
    OI↑+precio↑ = largos nuevos (+1); OI↑+precio↓ = cortos nuevos (-1); OI↓ = cierres (fuerza reducida a la mitad)."""
    ws = [(t, x) for t, x in oi if now_ms - ventana_ms <= t <= now_ms]
    if len(ws) < 3 or len(closes) < 10:
        return None
    ox = np.array([x for _, x in ws])
    do = ox[-1] - ox[0]
    sig_o = float(np.std(np.diff(ox))) * np.sqrt(len(ox) - 1)
    nb = max(2, min(len(closes) - 1, 5))
    dpx = float(closes[-1] - closes[-1 - nb])
    sig_p = float(np.std(np.diff(closes[-60:]))) * np.sqrt(nb)
    if sig_o <= 0 or sig_p <= 0 or abs(do) < sig_o or abs(dpx) < sig_p:
        return _feat(round(float(do), 3), 0, 0.0, real, tipo=None)
    up_px = dpx > 0
    if do > 0:
        lado, tipo, mult = (1, "largos nuevos", 1.0) if up_px else (-1, "cortos nuevos", 1.0)
    else:
        lado, tipo, mult = (1, "cierre de cortos", 0.5) if up_px else (-1, "cierre de largos", 0.5)
    return _feat(round(float(do), 3), lado, mult * min(1.0, abs(do) / (2 * sig_o)), real, tipo=tipo)


def liq_reales(liq: list[dict], now_ms: int, price: float, ventana_ms: int = 900_000, cerca_pct: float = 0.5) -> dict | None:
    """Liquidaciones REALES recibidas (campo separado de las estimadas). side 'long' liquidado = venta forzada (-1)."""
    xs = [x for x in liq or [] if now_ms - ventana_ms <= x["t"] <= now_ms]
    if not xs:
        return None
    lg = sum(x["usd"] for x in xs if x["side"] == "long")
    sh = sum(x["usd"] for x in xs if x["side"] == "short")
    cer = sum(x["usd"] for x in xs if price and abs(x["price"] / price - 1) * 100 <= cerca_pct)
    net = (sh - lg) / (sh + lg) if sh + lg else 0.0
    return _feat(round(net, 3), 0 if net == 0 else (1 if net > 0 else -1), abs(net) * min(1.0, len(xs) / 3), True,
                 largos_usd=round(lg), cortos_usd=round(sh), cerca_usd=round(cer), n=len(xs))


def liq_est(magnets: dict | None) -> dict | None:
    """Imanes de liquidación ESTIMADOS (liqmap): solo contexto, lado 0, fuera del score."""
    if not magnets:
        return None
    return {"valor": {k: (magnets.get(k) or [None])[0] for k in ("up", "down")}, "lado": 0, "fuerza": 0.0, "real": False,
            "estimado": True}


# ----------------------------------------------------------------------------- agregación
def compute_tf(a: dict, *, fp_bars: list[dict] | None = None, big: list[dict] | None = None, oi=None, liq=None, magnets=None,
               now_ms: int | None = None, tf_ms: int = 60_000, price: float | None = None, aprox: bool = False) -> dict:
    """a: arrays de velas CERRADAS (t,o,h,l,c,v,bv). Devuelve {"features", "score", "zonas", "fuente"}."""
    real = not aprox
    now_ms = int(now_ms if now_ms is not None else (a["t"][-1] + tf_ms if len(a["t"]) else 0))
    px = float(price if price else (a["c"][-1] if len(a["c"]) else 0.0))
    fpm = {int(b["t"]): b["levels"] for b in fp_bars or []}
    feats = {
        "absorcion": absorcion(a, fpm, real), "divergencia": divergencia(a, real), "delta": delta_pct(a, real),
        "agotamiento": agotamiento(a, real), "stacked": stacked(fp_bars, real),
        "big": big_netos(big or [], now_ms, 20 * tf_ms, real),
        "oi": oi_vs_precio(oi or [], a["c"], 5 * tf_ms, now_ms, real) if len(a["c"]) else None,
        "liq_real": liq_reales(liq or [], now_ms, px, max(tf_ms * 3, 900_000)),
    }
    feats = {k: v for k, v in feats.items() if v is not None}
    num = sum(PESOS[k] * f["lado"] * f["fuerza"] for k, f in feats.items())
    den = sum(PESOS[k] for k in feats)
    zonas = []
    for k in ("absorcion", "stacked"):
        f = feats.get(k)
        if f and f["lado"] and f.get("precio"):
            zonas.append({"precio": f["precio"], "lado": f["lado"], "tipo": k, "fuerza": f["fuerza"], "real": f["real"], "t": f.get("t")})
    d10 = _delta(a)[-10:] if len(a["c"]) else np.zeros(0)
    out = {"features": feats, "cvd_slope": round(float(d10.sum()), 6), "score": round(num / den, 3) if den else 0.0, "zonas": zonas,
           "fuente": "aggTrades+velas" if fp_bars else ("velas(taker_buy aprox.)" if aprox else "velas(taker_buy)"), "real": real}
    le = liq_est(magnets)
    if le:
        out["liq_est"] = le
    return out


def _f(p: float) -> str:
    return f"{p:,.0f}"


def razones(tf: str, o: dict) -> list[dict]:
    """Razones legibles con fuerza suficiente: [{"texto", "lado", "fuerza", "tf"}]."""
    out = []
    for k, f in o["features"].items():
        if not f["lado"] or f["fuerza"] < (0.5 if k in ("delta", "liq_real") else MIN_FUERZA_RAZON):
            continue
        s = f["lado"] > 0
        txt = {"absorcion": f"Absorción {'compradora' if s else 'vendedora'}" + (f" en {_f(f['precio'])}" if f.get("precio") else ""),
               "divergencia": f"Divergencia CVD {'alcista' if s else 'bajista'}",
               "agotamiento": f"Agotamiento del {'piso' if s else 'techo'} (delta decreciente)",
               "stacked": f"Desequilibrios {'compradores' if s else 'vendedores'} apilados" + (f" en {_f(f['precio'])}" if f.get("precio") else ""),
               "big": f"Grandes operaciones netas {'compradoras' if s else 'vendedoras'}",
               "oi": f"OI vs precio: {f.get('tipo')}",
               "liq_real": f"Liquidaciones reales de {'cortos' if s else 'largos'}",
               "delta": f"Delta {'comprador' if s else 'vendedor'} ({f['valor']:+.0f} % del volumen)"}[k]
        out.append({"texto": f"{txt} ({tf})", "lado": f["lado"], "fuerza": f["fuerza"], "tf": tf, "feature": k})
    return sorted(out, key=lambda r: -r["fuerza"])


def agregar(por_tf: dict[str, dict]) -> dict:
    """Snapshot final: score ponderado por temporalidad en [-1,1], razones, zonas de absorción y detalle por tf."""
    num = den = 0.0
    raz, zonas = [], []
    for tf, o in por_tf.items():
        w = TF_PESO.get(tf, 0.2)
        num += w * o["score"]
        den += w
        raz += razones(tf, o)
        zonas += [{**z, "tf": tf} for z in o["zonas"]]
    ref = [por_tf[t] for t in ("5m", "15m", "1m") if t in por_tf]          # claves planas que lee la web (snapshot.orderflow)
    ab = [{"precio": z["precio"], "lado": "compra" if z["lado"] > 0 else "venta", "t": z.get("t"), "tf": z["tf"],
           "fuerza": z["fuerza"]} for z in zonas if z["tipo"] == "absorcion"]
    dv = next((o["features"]["divergencia"]["tipo"] for o in ref if (o["features"].get("divergencia") or {}).get("lado")), None)
    oi = next((o["features"]["oi"]["valor"] for o in ref if "oi" in o["features"]), None)
    dl = next((o["features"]["delta"]["valor"] for o in ref if "delta" in o["features"]), None)
    return {"absorcion": ab, "cvd_slope": ref[0]["cvd_slope"] if ref else None, "divergencia": dv, "oi_delta": oi, "delta": dl,
            "score": round(num / den, 3) if den else 0.0, "razones": sorted(raz, key=lambda r: -r["fuerza"])[:6],
            "zonas": sorted(zonas, key=lambda z: -z["fuerza"])[:4], "por_tf": por_tf,
            "real": all(o["real"] for o in por_tf.values()) if por_tf else False}


def confirma(flujo: dict | None, d: int, umbral: float = UMBRAL_CONFIRMA) -> int:
    """+1 confirma la dirección d, -1 la veta (score contrario >= umbral), 0 neutro/sin datos."""
    if not flujo:
        return 0
    s = float(flujo.get("score") or 0.0) * d
    return 1 if s >= umbral else -1 if s <= -umbral else 0
