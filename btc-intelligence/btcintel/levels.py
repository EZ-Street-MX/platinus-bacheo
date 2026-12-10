"""Niveles de precio que usan los traders para stops/objetivos (solo numpy, todo causal).

`key_levels(arrays_1m, now_ms)` solo usa velas de 1 min YA CERRADAS en `now_ms` (t + 60 s <= now_ms);
agregar velas futuras no cambia el resultado. Convenciones (documentadas, no optimizadas):
sesiones por hora UTC: Asia 21-07, Europa 07-13, EE.UU. 13-21; semana = lunes 00:00 UTC; funding 00/08/16 UTC.

ADVERTENCIA: la ventaja predictiva de estos niveles y de las evidencias `context_evidence`
NO está validada con datos propios; las evidencias salen con peso 0 (solo contexto) hasta validarlas.
La "fuerza" es confluencia heurística (niveles a < 0.1 %), no una probabilidad.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from .features import Evidence

MIN_MS = 60_000
DAY_MS = 86_400_000
CONF_PCT = 0.001  # confluencia: niveles a < 0.1 %
_BASE = {"poc": 0.5, "vah": 0.4, "val": 0.4, "hvn": 0.3, "lvn": 0.3, "open": 0.35, "high": 0.4, "low": 0.4,
         "vwap": 0.4, "vwap_band": 0.25, "round": 0.2}


# ----------------------------------------------------------------------------- perfil de volumen
def volume_profile(h, l, v, tick: float = 10.0, va_pct: float = 0.70) -> dict | None:
    """Perfil por velas: el volumen de cada vela se reparte uniforme entre los bins que cubre [l, h].
    Devuelve poc, vah, val, hvn, lvn (listas de precios, centro del bin) o None sin volumen."""
    h = np.asarray(h, float); l = np.asarray(l, float); v = np.asarray(v, float)
    ok = (v > 0) & np.isfinite(h) & np.isfinite(l)
    if not ok.any():
        return None
    h, l, v = h[ok], l[ok], v[ok]
    lo = math.floor(l.min() / tick); hi = math.floor(h.max() / tick)
    n = hi - lo + 1
    hist = np.zeros(n)
    i0 = np.floor(l / tick).astype(int) - lo
    i1 = np.floor(h / tick).astype(int) - lo
    for a, b, vol in zip(i0, i1, v):
        hist[a:b + 1] += vol / (b - a + 1)
    centers = (np.arange(n) + lo + 0.5) * tick
    p = int(np.argmax(hist))
    total = hist.sum()
    lo_i = hi_i = p
    acc = hist[p]
    while acc < va_pct * total and (lo_i > 0 or hi_i < n - 1):
        up = hist[hi_i + 1] if hi_i < n - 1 else -1.0
        dn = hist[lo_i - 1] if lo_i > 0 else -1.0
        if up >= dn:
            hi_i += 1; acc += up
        else:
            lo_i -= 1; acc += dn
    hvn: list[float] = []; lvn: list[float] = []
    if n >= 5:
        k = np.array([1, 2, 3, 2, 1], float); k /= k.sum()
        sm = np.convolve(np.pad(hist, 2, mode="edge"), k, mode="valid")
        mean = sm[sm > 0].mean() if (sm > 0).any() else 0.0
        for j in range(1, n - 1):
            if sm[j] > sm[j - 1] and sm[j] >= sm[j + 1] and sm[j] > 1.2 * mean and j != p:
                hvn.append(float(centers[j]))
            elif sm[j] < sm[j - 1] and sm[j] <= sm[j + 1] and sm[j] < 0.6 * mean and lo_i <= j <= hi_i + 0:
                lvn.append(float(centers[j]))
    return {"poc": float(centers[p]), "vah": float(centers[hi_i] + tick / 2), "val": float(centers[lo_i] - tick / 2),
            "hvn": hvn, "lvn": lvn}


def volume_profile_trades(prices, qty, tick: float = 10.0, va_pct: float = 0.70) -> dict | None:
    """Igual que volume_profile pero con trades (cada trade cae en un solo bin)."""
    p = np.asarray(prices, float)
    return volume_profile(p, p, np.asarray(qty, float), tick, va_pct)


# ----------------------------------------------------------------------------- contexto temporal
def session_of(now_ms: int) -> str:
    hr = int(now_ms // 3_600_000) % 24
    return "Europa" if 7 <= hr < 13 else "EE.UU." if 13 <= hr < 21 else "Asia"


def next_funding_min(now_ms: int) -> int:
    """Minutos hasta el próximo cobro de funding (00/08/16 UTC); 0 si es justo la hora."""
    per = 8 * 3_600_000
    nxt = -(-int(now_ms) // per) * per
    return int(-(-(nxt - int(now_ms)) // MIN_MS))


def is_weekend(now_ms: int) -> bool:
    return ((int(now_ms // DAY_MS) + 3) % 7) >= 5  # 1970-01-01 fue jueves


def _week_start(now_ms: int) -> int:
    d = int(now_ms // DAY_MS)
    return (d - (d + 3) % 7) * DAY_MS


def _month_start(now_ms: int) -> int:
    dt = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc)
    return int(datetime(dt.year, dt.month, 1, tzinfo=timezone.utc).timestamp() * 1000)


# ----------------------------------------------------------------------------- niveles
def _add(out: list, price: float, kind: str, label: str) -> None:
    if price is not None and np.isfinite(price) and price > 0:
        out.append({"price": float(price), "kind": kind, "strength": _BASE.get(kind, 0.3), "label": label})


def _ohlc_levels(out, a, m, name: str) -> None:
    if not m.any():
        return
    idx = np.flatnonzero(m)
    _add(out, a["o"][idx[0]], "open", f"Apertura {name}")
    _add(out, a["h"][idx].max(), "high", f"Máx {name}")
    _add(out, a["l"][idx].min(), "low", f"Mín {name}")


def _profile_levels(out, a, m, name: str, tick: float) -> dict | None:
    if not m.any():
        return None
    pr = volume_profile(a["h"][m], a["l"][m], a["v"][m], tick)
    if pr is None:
        return None
    _add(out, pr["poc"], "poc", f"POC {name}")
    _add(out, pr["vah"], "vah", f"VAH {name}")
    _add(out, pr["val"], "val", f"VAL {name}")
    for x in pr["hvn"]:
        _add(out, x, "hvn", f"HVN {name}")
    for x in pr["lvn"]:
        _add(out, x, "lvn", f"LVN {name}")
    return pr


def _vwap_levels(out, a, m, name: str) -> None:
    if not m.any():
        return
    tp = (a["h"][m] + a["l"][m] + a["c"][m]) / 3.0
    w = a["v"][m]
    if w.sum() <= 0:
        return
    vw = float((tp * w).sum() / w.sum())
    sd = float(math.sqrt(max(((tp - vw) ** 2 * w).sum() / w.sum(), 0.0)))
    _add(out, vw, "vwap", f"VWAP {name}")
    for k in (1, 2):
        _add(out, vw + k * sd, "vwap_band", f"VWAP {name} +{k}σ")
        _add(out, vw - k * sd, "vwap_band", f"VWAP {name} -{k}σ")


def _confluence(levels: list[dict]) -> None:
    pr = np.array([x["price"] for x in levels])
    for i, x in enumerate(levels):
        n = int((np.abs(pr - x["price"]) / x["price"] < CONF_PCT).sum()) - 1
        x["confluence"] = n
        x["strength"] = round(min(1.0, x["strength"] + 0.2 * n), 3)


def key_levels(a: dict, now_ms: int, tick: float | None = None, round_range_pct: float = 0.05) -> dict:
    """a: arrays de velas 1m con t (ms, apertura), o,h,l,c,v. Solo velas cerradas a `now_ms`."""
    now_ms = int(now_ms)
    ctx = {"session": session_of(now_ms), "next_funding_min": next_funding_min(now_ms), "weekend": is_weekend(now_ms)}
    t = np.asarray(a["t"], float)
    m_ok = t + MIN_MS <= now_ms
    if not m_ok.any():
        return {"levels": [], **ctx}
    s = {k: np.asarray(a[k], float)[m_ok] for k in ("t", "o", "h", "l", "c", "v")}
    t = s["t"]
    last = float(s["c"][-1])
    tick = tick or max(1.0, round(last * 0.0001))  # ~0.01 % del precio
    day0 = (now_ms // DAY_MS) * DAY_MS
    out: list[dict] = []
    today = t >= day0
    prev = (t >= day0 - DAY_MS) & (t < day0)
    wk = t >= _week_start(now_ms)
    mo = t >= _month_start(now_ms)
    _ohlc_levels(out, s, today, "día")
    _ohlc_levels(out, s, prev, "día ant")
    _ohlc_levels(out, s, wk, "semana")
    _ohlc_levels(out, s, mo, "mes")
    _profile_levels(out, s, today, "día", tick)
    _profile_levels(out, s, prev, "día ant", tick)
    _profile_levels(out, s, t >= now_ms - 7 * DAY_MS, "7d", tick)
    _vwap_levels(out, s, today, "día")
    _vwap_levels(out, s, wk, "sem")
    for step, kind_w in ((500, 0.2), (1000, 0.3)):
        lo, hi = last * (1 - round_range_pct), last * (1 + round_range_pct)
        for p in range(int(math.ceil(lo / step)) * step, int(hi) + 1, step):
            if step == 500 and p % 1000 == 0:
                continue
            _add(out, p, "round", f"Redondo {p}")
            out[-1]["strength"] = kind_w
    _confluence(out)
    out.sort(key=lambda x: x["price"])
    return {"levels": out, **ctx}


def nearest(levels, price: float, side: str, margin_pct: float = 0.001, min_strength: float = 0.0) -> dict | None:
    """Nivel más próximo por encima ('above'/'up'/'long target') o por debajo ('below'/'down') de `price`,
    separado al menos `margin_pct` (para no tomar un nivel pegado al precio). None si no hay."""
    lv = levels["levels"] if isinstance(levels, dict) else levels
    up = side in ("above", "up", "arriba")
    c = [x for x in lv if x["strength"] >= min_strength and
         ((x["price"] >= price * (1 + margin_pct)) if up else (x["price"] <= price * (1 - margin_pct)))]
    if not c:
        return None
    return min(c, key=lambda x: abs(x["price"] - price))


# ----------------------------------------------------------------------------- evidencias (sin validar)
def context_evidence(kl: dict, a: dict, tol_pct: float = 0.0005) -> list[Evidence]:
    """Evidencias de contexto con peso 0 (NO validadas; hipótesis a probar en backtest).
    - precio en LVN: movimiento rápido probable (dirección 0).
    - rechazo en VAH/VAL: la última vela perforó el borde y cerró dentro del área de valor.
    - aceptación sobre/bajo POC: últimas 3 velas cerraron del mismo lado del POC (día)."""
    ev: list[Evidence] = []
    lv = kl["levels"]
    if not lv or len(a["c"]) < 3:
        return ev
    c = np.asarray(a["c"], float); hh = float(a["h"][-1]); ll = float(a["l"][-1]); px = float(c[-1])
    for x in lv:
        if x["kind"] == "lvn" and abs(px - x["price"]) / px < tol_pct:
            ev.append(Evidence("ctx_lvn", 0, 0.5, "contexto", f"Precio en nodo de bajo volumen ({x['label']}): movimiento rápido posible", 0.0))
            break
    for x in lv:
        if x["kind"] == "vah" and hh > x["price"] >= px:
            ev.append(Evidence("ctx_vah_rej", -1, 0.5, "contexto", f"Rechazo en {x['label']}", 0.0))
        elif x["kind"] == "val" and ll < x["price"] <= px:
            ev.append(Evidence("ctx_val_rej", 1, 0.5, "contexto", f"Rechazo en {x['label']}", 0.0))
    pocs = [x for x in lv if x["kind"] == "poc" and x["label"].endswith("día")]
    if pocs:
        p = pocs[0]["price"]
        if (c[-3:] > p).all():
            ev.append(Evidence("ctx_poc_acc", 1, 0.4, "contexto", "Aceptación sobre POC del día", 0.0))
        elif (c[-3:] < p).all():
            ev.append(Evidence("ctx_poc_acc", -1, 0.4, "contexto", "Aceptación bajo POC del día", 0.0))
    return ev


# ----------------------------------------------------------------------------- nivel clave (el más relevante ahora)
NK_MIN = 0.5          # fuerza mínima para ser nivel clave (heurística, no probabilidad)
NK_NEAR_PCT = 0.0015  # a ≤ 0.15 % del nivel: "cerca"
NK_BREAK_PCT = 0.0005  # cruce > 0.05 % al otro lado = roto
NK_ZONA_PCT = 0.0005   # a <= 0.05 % del nivel: el precio está "dentro de la zona" (no hay distancia útil que mostrar)


def nk_texto(k: dict) -> str:
    """Descripción coherente del nivel clave: dentro de la zona / roto (con su rol anterior) / soporte|resistencia a X %."""
    if k.get("dentro_zona"):
        return "dentro de la zona"
    d = k.get("distancia_pct")
    dist = f" ({d:+.2f} %)" if d is not None else ""
    if k.get("roto"):
        orig = k.get("tipo_orig") or ("soporte" if k["tipo"] == "resistencia" else "resistencia")
        return f"{orig} perdido, ahora {k['tipo']}{dist}" if orig == "soporte" else f"{orig} superada, ahora {k['tipo']}{dist}"
    return f"{k['tipo']}{dist}"


_NK_RAZON = {"poc": "POC", "vah": "VAH", "val": "VAL", "hvn": "HVN", "lvn": "LVN", "vwap": "VWAP", "vwap_band": "VWAP σ",
             "round": "número redondo", "high": "swing", "low": "swing", "open": "apertura"}


def _toques(a: dict | None, price: float, n: int = 4320, tol: float = 0.0005) -> int:
    """Velas de 1m (últimas n) cuyo rango tocó el nivel ±tol. Real (histórico)."""
    if not a or not len(a.get("h", [])):
        return 0
    h, l = np.asarray(a["h"], float)[-n:], np.asarray(a["l"], float)[-n:]
    return int(((h >= price * (1 - tol)) & (l <= price * (1 + tol))).sum())


def _nk_cands(levels: list[dict], px: float, liqs: list | None = None, mag: dict | None = None,
              absorcion: list | None = None, oi_delta: float | None = None) -> list[tuple]:
    """Candidatos a nivel clave (a <= 3 % de px): tuplas (fuerza, precio, razones, nivel, estadistica|None, puntuación sin tope).
    Fuerza = fuerza heurística + bonos por liquidaciones reales/estimadas/absorción cerca + peso validado (NK_STATS)."""
    liqs, absorcion = liqs or [], absorcion or []
    est = [x for k in ("up", "down") for x in ((mag or {}).get(k) or [])]
    cands = []
    for x in levels:
        p = x["price"]
        if abs(p / px - 1) > 0.03:
            continue
        razones, f = [], x["strength"]
        near = [y for y in levels if abs(y["price"] - p) / p < CONF_PCT]
        for y in near:
            r = _NK_RAZON.get(y["kind"])
            if r and r not in razones:
                razones.append(r)
        real = [e for e in liqs if abs(e["price"] / p - 1) <= NK_NEAR_PCT]
        if real:
            f += 0.2
            razones.append("liquidaciones reales")
        if any(abs(m["price"] / p - 1) <= NK_NEAR_PCT for m in est):
            f += 0.1
            razones.append("liquidaciones estimadas")
        ab = [z for z in absorcion if z.get("precio") and abs(z["precio"] / p - 1) <= NK_NEAR_PCT]
        if ab:
            f += 0.15
            razones.append("absorción")
        if oi_delta is not None and (est and any(abs(m["price"] / p - 1) <= NK_NEAR_PCT for m in est)):
            razones.append("OI")
        st = _nk_stat(near)
        if st:
            f += float(st.get("peso", 0.0))
        s0 = x["strength"]                         # sin tope (la fuerza satura en 1.0 con confluencia): solo para ordenar
        raw = f - s0 + (s0 if s0 < 1.0 else _BASE.get(x["kind"], 0.3) + 0.2 * x.get("confluence", 0))
        cands.append((min(1.0, f), p, razones, x, st, raw))
    return cands


def _nk_pack(c: tuple, px: float, a: dict | None) -> dict:
    f, p, raz, _, st = c[:5]
    out = {"precio": round(p, 1), "tipo": "soporte" if p < px else "resistencia", "fuerza": round(f, 3),
           "distancia_pct": round((p / px - 1) * 100, 3), "razones": raz, "toques": _toques(a, p),
           "roto": False, "cerca": abs(p / px - 1) <= NK_NEAR_PCT, "dentro_zona": abs(p / px - 1) <= NK_ZONA_PCT}
    if st:
        out["estadistica"] = {k: st[k] for k in ("propiedad", "texto", "n", "ic") if k in st}
    return out


def _nk_pick(cands: list[tuple], px: float, min_strength: float = NK_MIN) -> dict[str, tuple | None]:
    """Por lado: de los 2 candidatos más cercanos con fuerza >= min, el más fuerte (empate: el más cercano)."""
    out: dict[str, tuple | None] = {"soporte": None, "resistencia": None}
    for tipo, sel in (("soporte", lambda c: c[1] < px), ("resistencia", lambda c: c[1] > px)):
        side = sorted((c for c in cands if sel(c) and c[0] >= min_strength), key=lambda c: abs(c[1] - px))[:2]
        if side:
            out[tipo] = max(side, key=lambda c: (c[0], -abs(c[1] - px)))
    return out


def nivel_clave(levels: list[dict], px: float, now_ms: int, a: dict | None = None, liqs: list | None = None,
                mag: dict | None = None, absorcion: list | None = None, oi_delta: float | None = None,
                min_strength: float = NK_MIN) -> dict:
    """Devuelve {"nivel_clave": dict|None, "soporte": dict|None, "resistencia": dict|None, "t_calc": ms} (sin estado).
    Candidatos: 2 niveles más cercanos con fuerza ≥ min arriba y 2 abajo; gana el más fuerte (empate: el más cercano).
    Fuerza = fuerza heurística del nivel + bonos por liquidaciones REALES (+0.2) / estimadas (+0.1) / absorción (+0.15)
    cerca del nivel (≤ 0.15 %). Razones solo de fuentes presentes. Sin nivel con fuerza mínima → None (no se inventa).
    Para mostrar en vivo usar NivelClaveTracker (recalcula al cierre 5m con histéresis)."""
    cands = _nk_cands(levels, px, liqs, mag, absorcion, oi_delta)
    pick = _nk_pick(cands, px, min_strength)
    out: dict = {"nivel_clave": None, "soporte": None, "resistencia": None, "t_calc": int(now_ms)}
    best = [c for c in pick.values() if c]
    for tipo, c in pick.items():
        if c:
            out[tipo] = _nk_pack(c, px, a)
    if best:
        out["nivel_clave"] = _nk_pack(max(best, key=lambda c: (c[0], -abs(c[1] - px))), px, a)
    for k, v in out.items():                       # jerarquía: el nivel clave es nivel 1 (fuerte); soporte/resistencia, nivel 2
        if isinstance(v, dict) and "precio" in v:
            v["nivel"] = 1 if k == "nivel_clave" else 2
    return out


def nivel_clave_tick(st: dict | None, px: float) -> dict | None:
    """Actualiza distancia/cerca con el precio actual sin recalcular; si el precio cruza el nivel clave (> 0.05 %)
    lo marca roto y cambia su rol (soporte↔resistencia) hasta el próximo recálculo. Devuelve copia."""
    if not st:
        return st
    out = dict(st)
    k = out.get("nivel_clave")
    if k:
        k = dict(k)
        p = k["precio"]
        orig = k.get("tipo_orig", k["tipo"])
        if (orig == "soporte" and px < p * (1 - NK_BREAK_PCT)) or (orig == "resistencia" and px > p * (1 + NK_BREAK_PCT)):
            k["roto"], k["tipo_orig"], k["tipo"] = True, orig, "resistencia" if orig == "soporte" else "soporte"
        elif k.get("roto"):
            k["tipo"] = "resistencia" if orig == "soporte" else "soporte"
        k["distancia_pct"] = round((p / px - 1) * 100, 3)
        k["cerca"] = abs(p / px - 1) <= NK_NEAR_PCT
        k["dentro_zona"] = abs(p / px - 1) <= NK_ZONA_PCT
        if k["dentro_zona"]:                      # dentro de la zona no hay soporte/resistencia "roto" que valga
            k["roto"] = False
            k["tipo"] = orig
        k["texto"] = nk_texto(k)
        out["nivel_clave"] = k
    return out


# ----------------------------------------------------------------------------- estadística validada por tipo (niveles_v2)
NK_STATS_PATH = Path(__file__).resolve().parent / "validated" / "niveles_v2.json"


def nk_tipo(label: str, kind: str) -> str | None:
    """Tipo de nivel del estudio docs/research/niveles_v2.md a partir de la etiqueta de key_levels (None si no aplica)."""
    lab = label or ""
    if kind in ("high", "low"):
        return "max_min_dia_ant" if lab.endswith("día ant") else "max_min_semana" if lab.endswith("semana") else None
    if kind == "open":
        return "apertura_dia" if lab == "Apertura día" else "apertura_semana" if lab == "Apertura semana" else None
    if kind == "round":
        return "redondo"
    if kind == "poc" and lab.endswith("día ant"):
        return "poc_dia_ant"
    if kind in ("vah", "val") and lab.endswith("día ant"):
        return "vah_val_dia_ant"
    if kind == "hvn" and lab.endswith("día ant"):
        return "hvn_dia_ant"
    if kind == "swing":
        return "swing_" + lab.split()[-1] if lab else None
    return None


def _load_stats() -> dict:
    """Solo tipos que pasaron el holdout (lo escribe btcintel.research.levels_v2 --write). Vacío si ninguno."""
    try:
        d = json.loads(NK_STATS_PATH.read_text())
        return {k: v for k, v in (d.get("validados") or {}).items() if v.get("texto")}
    except (OSError, ValueError):
        return {}


NK_STATS: dict = _load_stats()


def _nk_stat(near: list[dict]) -> dict | None:
    """Estadística validada del tipo más favorable entre los niveles confluentes (o None)."""
    best = None
    for y in near:
        st = NK_STATS.get(nk_tipo(y.get("label", ""), y.get("kind", "")) or "")
        if st and (best is None or st.get("peso", 0) > best.get("peso", 0)):
            best = st
    return best


# ----------------------------------------------------------------------------- nivel clave estable (histéresis)
NK_BAR_MS = 300_000      # se recalcula solo al cierre de cada vela de 5m
NK_RATIO = 1.3           # un rival debe puntuar >= 30 % más para desplazar al nivel mostrado
NK_IDLE_MS = 3_600_000   # >= 60 min sin tocarlo: puede ser reemplazado (si hay otro candidato)
NK_TOUCH_PCT = NK_ZONA_PCT
NK_KEY_MAX_PCT = 0.01    # el nivel clave se elige entre 0.15 % y 1 % del cierre 5m: el de mayor puntuación (no el más cercano)


def _closed_5m(a: dict | None, bar_start: int, since: int | None) -> tuple[float | None, np.ndarray, np.ndarray]:
    """(cierre de la última vela 5m cerrada antes de bar_start, highs y lows 1m desde `since`) con velas 1m cerradas."""
    if not a or not len(a.get("t", [])):
        return None, np.empty(0), np.empty(0)
    t = np.asarray(a["t"], float)
    ok = t + MIN_MS <= bar_start
    if not ok.any():
        return None, np.empty(0), np.empty(0)
    c5 = float(np.asarray(a["c"], float)[ok][-1])
    m = ok & (t >= (since if since is not None else bar_start - NK_BAR_MS))
    return c5, np.asarray(a["h"], float)[m], np.asarray(a["l"], float)[m]


class NivelClaveTracker:
    """Nivel clave / soporte / resistencia ESTABLES. Recalcula solo al cerrar cada vela de 5m y mantiene el nivel mostrado
    hasta que (a) un cierre 5m lo rompa (> NK_BREAK_PCT al otro lado), (b) otro del mismo lado puntúe >= NK_RATIO veces más, o
    (c) pasen >= NK_IDLE_MS sin tocarlo y el recálculo proponga otro. Entre cierres solo se actualizan distancia/cerca/zona;
    'roto' y el rol solo cambian al cierre 5m (no por tick). Medición antes/después: docs/research/niveles_v2.md."""

    def __init__(self, ratio: float = NK_RATIO, idle_ms: int = NK_IDLE_MS, bar_ms: int = NK_BAR_MS) -> None:
        self.ratio, self.idle_ms, self.bar_ms = ratio, idle_ms, bar_ms
        self.bar: int | None = None
        self.t_last: int | None = None
        self.held: dict[str, dict | None] = {"soporte": None, "resistencia": None, "clave": None}
        self.meta: dict[str, dict] = {}            # por lado: score vigente y último toque (fuera del snapshot)
        self.broken: dict[float, str] = {}         # precio roto -> rol original (para "soporte perdido, ahora resistencia")
        self.out: dict | None = None
        self.motivos: dict[str, int] = {}          # diagnóstico: cuántas veces cambió cada lado y por qué

    def _motivo(self, k: str) -> None:
        self.motivos[k] = self.motivos.get(k, 0) + 1

    def update(self, levels: list[dict], px: float, now_ms: int, a=None, liqs=None, mag=None, absorcion=None,
               oi_delta=None, min_strength: float = NK_MIN) -> dict | None:
        """a: arrays 1m (o función que los devuelve, para no copiarlos cada segundo). Devuelve la vista con px actual."""
        bar = int(now_ms // self.bar_ms)
        if levels and px == px and (bar != self.bar or self.out is None):
            self.bar = bar
            self._recalc(levels, px, int(now_ms), a() if callable(a) else a, liqs, mag, absorcion, oi_delta, min_strength)
        return self.view(px)

    def _hold(self, slot: str, f: tuple | None, ref: float, now: int, hh, ll, score, a) -> None:
        """Aplica las reglas (a) ruptura con cierre 5m, (b) rival >= ratio, (c) inactivo >= idle_ms a un hueco."""
        h, m = self.held.get(slot), self.meta.get(slot, {})
        if h is not None:
            p = h["precio"]
            if hh.size and ((ll <= p * (1 + NK_TOUCH_PCT)) & (hh >= p * (1 - NK_TOUCH_PCT))).any():
                m["t_touch"] = now
            sc = score(p)
            if sc is not None:
                m["score"] = sc
            differs = f is not None and abs(f[1] / p - 1) >= CONF_PCT
            role = h["tipo"]
            if (role == "soporte" and ref < p * (1 - NK_BREAK_PCT)) or (role == "resistencia" and ref > p * (1 + NK_BREAK_PCT)):
                self.broken[p] = h.get("tipo_orig") if h.get("roto") else role
                self._motivo(f"{slot}:ruptura")
                h = None
            elif differs and f[-1 if slot == "clave" else 0] >= self.ratio * m.get("score", 0.0):
                self._motivo(f"{slot}:rival")
                h = None
            elif differs and now - m.get("t_touch", now) >= self.idle_ms:
                self._motivo(f"{slot}:inactivo")
                h = None
        if h is None and f is not None:
            h = _nk_pack(f, ref, a)
            orig = next((s for q, s in self.broken.items() if abs(q / f[1] - 1) < CONF_PCT and s != h["tipo"]), None)
            if orig:                                        # nivel roto que ahora cumple el rol contrario
                h["roto"], h["tipo_orig"] = True, orig
            h["nivel"] = 1 if slot == "clave" else 2
            m = {"score": f[-1 if slot == "clave" else 0], "t_touch": now, "desde": now}
        self.held[slot], self.meta[slot] = h, m

    def _recalc(self, levels, px, now, a, liqs, mag, absorcion, oi_delta, min_strength) -> None:
        bar_start = int(now // self.bar_ms) * self.bar_ms
        c5, hh, ll = _closed_5m(a, bar_start, self.t_last)
        self.t_last = bar_start
        ref = c5 if c5 is not None else px
        cands = _nk_cands(levels, ref, liqs, mag, absorcion, oi_delta)
        fresh = _nk_pick(cands, ref, min_strength)
        kc = [c for c in cands if c[0] >= min_strength and NK_NEAR_PCT <= abs(c[1] / ref - 1) <= NK_KEY_MAX_PCT]
        fresh["clave"] = max(kc, key=lambda c: (round(c[-1], 6), -abs(c[1] - ref))) if kc else None
        for slot in ("soporte", "resistencia", "clave"):
            idx = -1 if slot == "clave" else 0
            self._hold(slot, fresh[slot], ref, now, hh, ll,
                       lambda p, i=idx: max([c[i] for c in cands if abs(c[1] / p - 1) < CONF_PCT], default=None), a)
        self.broken = {q: s for q, s in self.broken.items() if abs(q / ref - 1) <= 0.03}
        k = self.held.get("clave")
        self.out = {"nivel_clave": k, "soporte": self.held["soporte"], "resistencia": self.held["resistencia"],
                    "t_calc": now, "t_desde": self.meta["clave"].get("desde") if k else None}

    def view(self, px: float) -> dict | None:
        if self.out is None:
            return None
        out = dict(self.out)
        for k in ("nivel_clave", "soporte", "resistencia"):
            v = out.get(k)
            if not v:
                continue
            v = dict(v)
            p = v["precio"]
            v["distancia_pct"] = round((p / px - 1) * 100, 3) if px == px and px else v.get("distancia_pct")
            if px == px and px:
                v["cerca"] = abs(p / px - 1) <= NK_NEAR_PCT
                v["dentro_zona"] = abs(p / px - 1) <= NK_ZONA_PCT
            v["texto"] = nk_texto(v)
            out[k] = v
        return out
