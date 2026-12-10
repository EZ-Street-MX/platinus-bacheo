"""Zonas de soporte/resistencia INTRADIA para 1m y 5m (solo numpy, causal: solo velas 1m CERRADAS en now_ms).

Fuentes (datos reales del motor): swings fractales, max/min de la hora y sesion previas, VWAP de sesion y bandas,
HVN/POC de las ultimas 4 h, zonas de absorcion, numeros redondos y liquidaciones REALES (las estimadas no se usan).
Zona = rango de precio (ancho ~0.5 x ATR 5m) donde coinciden fuentes; fuerza 0..1 = confluencia + toques con rechazo.
'fuerza' = confluencia heuristica, NO probabilidad de rebote (docs/research/niveles.md: sin ventaja frente al azar). Sin confluencia suficiente se devuelven menos zonas.
"""
from __future__ import annotations

import numpy as np

from . import levels as lv

MIN_MS = 60_000
TF_MIN = {"1m": 1, "5m": 5}
HIST_H = {"1m": 6, "5m": 24}          # horas de historia por temporalidad
MIN_FUERZA = 0.3
W = {"swing": 0.30, "hora": 0.35, "sesion": 0.35, "vwap": 0.40, "vwap_band": 0.25, "poc": 0.50, "hvn": 0.35,
     "abs": 0.45, "r250": 0.12, "r500": 0.22, "r1000": 0.35, "liq": 0.30}
LBL = {"swing": "swing", "hora": "H1", "sesion": "ses", "vwap": "VWAP", "vwap_band": "VWAP±", "poc": "POC", "hvn": "HVN",
       "abs": "abs", "r250": "250", "r500": "500", "r1000": "1000", "liq": "liq"}


def _agg(a: dict, m: int) -> dict:
    """Agrega velas 1m (cerradas) a m minutos, alineadas a multiplos de m; descarta la vela incompleta final."""
    if m == 1:
        return a
    t = a["t"]; g = (t // (m * MIN_MS)).astype(np.int64)
    out = {k: [] for k in ("t", "o", "h", "l", "c", "v")}
    for gi in np.unique(g):
        i = np.where(g == gi)[0]
        if len(i) < m:
            continue
        out["t"].append(gi * m * MIN_MS); out["o"].append(a["o"][i[0]]); out["h"].append(a["h"][i].max())
        out["l"].append(a["l"][i].min()); out["c"].append(a["c"][i[-1]]); out["v"].append(a["v"][i].sum())
    return {k: np.asarray(v, float) for k, v in out.items()}


def _atr(a: dict, n: int = 14) -> float:
    if len(a["c"]) < 3:
        return float("nan")
    pc = a["c"][:-1]
    tr = np.maximum(a["h"][1:] - a["l"][1:], np.maximum(abs(a["h"][1:] - pc), abs(a["l"][1:] - pc)))
    return float(tr[-n:].mean())


def _swings(b: dict, n: int) -> list[tuple[float, str]]:
    out = []
    h, l = b["h"], b["l"]
    for i in range(n, len(h) - n):
        if h[i] == h[i - n:i + n + 1].max() and h[i] > h[i - 1]:
            out.append((float(h[i]), "swing"))
        if l[i] == l[i - n:i + n + 1].min() and l[i] < l[i - 1]:
            out.append((float(l[i]), "swing"))
    return out


def _session_start(now_ms: int) -> int:
    hr = (now_ms // 3_600_000) % 24
    start_h = 21 if hr >= 21 else 13 if hr >= 13 else 7 if hr >= 7 else -3
    return (now_ms // 86_400_000) * 86_400_000 + start_h * 3_600_000


def candidates(a1: dict, now_ms: int, px: float, absorb=None, liqs=None) -> list[tuple[float, str]]:
    """Candidatos (precio, tipo) comunes; los swings se agregan por temporalidad."""
    c: list[tuple[float, str]] = []
    t = a1["t"]
    h0 = now_ms // 3_600_000 * 3_600_000
    m = (t >= h0 - 3_600_000) & (t < h0)                       # hora previa completa
    if m.any():
        c += [(float(a1["h"][m].max()), "hora"), (float(a1["l"][m].min()), "hora")]
    s0 = _session_start(now_ms)
    ms = (t >= s0 - 8 * 3_600_000) & (t < s0)                  # sesion previa (aprox. 8 h)
    if ms.sum() > 30:
        c += [(float(a1["h"][ms].max()), "sesion"), (float(a1["l"][ms].min()), "sesion")]
    m = t >= s0                                                # VWAP de la sesion actual y bandas 1 sigma
    if m.sum() >= 15 and a1["v"][m].sum() > 0:
        tp = (a1["h"][m] + a1["l"][m] + a1["c"][m]) / 3; v = a1["v"][m]
        vw = float((tp * v).sum() / v.sum()); sd = float(np.sqrt(max((v * (tp - vw) ** 2).sum() / v.sum(), 0)))
        c.append((vw, "vwap"))
        if sd > 0:
            c += [(vw + sd, "vwap_band"), (vw - sd, "vwap_band")]
    m = t >= now_ms - 4 * 3_600_000                            # perfil de las ultimas 4 h
    if m.sum() >= 30:
        pr = lv.volume_profile(a1["h"][m], a1["l"][m], a1["v"][m], tick=max(1.0, round(px * 0.00005)))
        if pr:
            c.append((float(pr["poc"]), "poc")); c += [(float(x), "hvn") for x in pr["hvn"]]
    for z in absorb or []:
        if z.get("precio"):
            c.append((float(z["precio"]), "abs"))
    cut = now_ms - 4 * 3_600_000
    for x in liqs or []:
        if x.get("t", 0) >= cut and x.get("usd", 0) >= 50_000:
            c.append((float(x["price"]), "liq"))
    for step, k in ((250, "r250"), (500, "r500"), (1000, "r1000")):
        base = round(px / step) * step
        for j in (-2, -1, 0, 1, 2):
            q = base + j * step
            if abs(q / px - 1) <= 0.012 and not (k == "r250" and q % 500 == 0) and not (k == "r500" and q % 1000 == 0):
                c.append((float(q), k))
    return c


def _touches(b: dict, d: float, h: float, tipo: str, tol: float) -> int:
    n = 0
    for lo, hi, cl in zip(b["l"], b["h"], b["c"]):
        if tipo == "soporte" and lo <= h + tol and lo >= d - 3 * tol and cl > h:
            n += 1
        elif tipo == "resistencia" and hi >= d - tol and hi <= h + 3 * tol and cl < d:
            n += 1
    return n


def nivel_de(fuerza: float, n_razones: int, tf: str) -> int:
    """Jerarquía visual 1 fuerte / 2 medio / 3 menor por confluencia y temporalidad (NO es probabilidad de rebote)."""
    if fuerza >= 0.7 and n_razones >= 2 and (tf == "5m" or fuerza >= 0.85):
        return 1
    return 2 if (fuerza >= 0.5 or tf == "5m") else 3


def compute_tf(tf: str, a1: dict, now_ms: int, absorb=None, liqs=None) -> list[dict]:
    """Zonas de la temporalidad `tf` ('1m'|'5m'); a1 = arrays 1m (se descartan las no cerradas)."""
    n = int((a1["t"] + MIN_MS <= now_ms).sum())
    a1 = {k: v[:n] for k, v in a1.items()}
    if n < 60:
        return []
    px = float(a1["c"][-1])
    b5 = _agg(a1, 5)
    atr = _atr(b5)
    if not np.isfinite(atr) or atr <= 0:
        return []
    width = max(0.5 * atr, px * 0.0002)
    cut = now_ms - HIST_H[tf] * 3_600_000
    bt = _agg(a1, TF_MIN[tf]) if tf == "5m" else a1
    sel = bt["t"] >= cut
    bt = {k: v[sel] for k, v in bt.items()}
    cand = candidates(a1, now_ms, px, absorb, liqs) + _swings(bt, 2 if tf == "5m" else 3)
    cand = [x for x in cand if abs(x[0] / px - 1) <= 0.02]
    cand.sort()
    groups: list[list] = []
    for p, k in cand:                                          # agrupar: miembros a <= width del primero del grupo
        if groups and p - groups[-1][0][0] <= width:
            groups[-1].append((p, k))
        else:
            groups.append([(p, k)])
    b5r = {k: v[b5["t"] >= cut] for k, v in b5.items()}
    last_cl = b5["c"][-12:]
    zones = []
    for g in groups:
        kinds = {}
        for _, k in g:
            kinds[k] = max(kinds.get(k, 0), W[k])
        ps = [q for q, _ in g]
        mid = (min(ps) + max(ps)) / 2
        d, h = min(min(ps), mid - width / 2), max(max(ps), mid + width / 2)
        nk = 1.0
        for w in kinds.values():
            nk *= 1 - w
        base = 1 - nk
        tipo = "soporte" if (d + h) / 2 <= px else "resistencia"
        roto = False
        if tipo == "resistencia" and len(last_cl) >= 2 and last_cl[-1] < d and (last_cl[:-1] > h).any():
            roto = True            # soporte perdido: cierre 5m por debajo -> ahora resistencia
        if tipo == "soporte" and len(last_cl) >= 2 and last_cl[-1] > h and (last_cl[:-1] < d).any():
            roto = True            # resistencia superada -> ahora soporte
        tq = _touches(b5r, d, h, tipo, width * 0.25)
        fuerza = min(1.0, base + min(0.2, 0.05 * tq))
        if len(kinds) < 2 and fuerza < MIN_FUERZA + 0.05 and not tq:
            continue
        if fuerza < MIN_FUERZA:
            continue
        if roto:
            fuerza *= 0.8
        zones.append({"desde": round(d, 1), "hasta": round(h, 1), "tipo": tipo, "fuerza": round(fuerza, 2), "toques": tq,
                      "razones": [LBL[k] for k in sorted(kinds, key=lambda k: -kinds[k])], "roto": roto,
                      "nivel": nivel_de(fuerza, len(kinds), tf)})
    out: list[dict] = []
    for tipo in ("soporte", "resistencia"):
        z = sorted((x for x in zones if x["tipo"] == tipo), key=lambda x: abs((x["desde"] + x["hasta"]) / 2 - px))
        pick: list[dict] = []
        for x in z:                                            # sin zonas superpuestas: gana la mas cercana
            if all(x["desde"] >= y["hasta"] or x["hasta"] <= y["desde"] for y in pick):
                pick.append(x)
        out += pick[:3]
    return sorted(out, key=lambda x: x["desde"])


HOLD_RATIO = 1.3          # una zona nueva que se solapa debe tener fuerza >= 30 % mayor para reemplazar a la mostrada
HOLD_MIN_DELTA = 0.1      # ... y al menos +0.1 absoluto (fuerzas bajas: 0.30 -> 0.39 no es "claramente mayor")
HOLD_IDLE_MS = 3_600_000  # >= 60 min sin tocarla y ausente del recalculo: se retira
BREAK_BUF = 0.25          # ruptura = cierre 5m mas alla del borde en >= 25 % del ancho de la zona (no un roce)
BAR_MS = 300_000          # ambas temporalidades se recalculan solo al cierre de cada vela de 5m


def _overlap(x: dict, y: dict) -> bool:
    return not (x["desde"] >= y["hasta"] or x["hasta"] <= y["desde"])


def hold_zones(held: list[dict], fresh: list[dict], c5: float | None, hh, ll, now: int, t_touch: dict,
               ratio: float = HOLD_RATIO, idle_ms: int = HOLD_IDLE_MS, per_side: int = 3,
               min_delta: float = HOLD_MIN_DELTA) -> list[dict]:
    """Histeresis: una zona mostrada se mantiene hasta que (a) un cierre 5m la rompa (soporte: cierre < desde; resistencia:
    cierre > hasta), (b) una zona nueva DISTINTA (se solapa pero su centro cae fuera; si cae dentro es la misma zona
    re-detectada y se conserva la mostrada) tenga fuerza >= ratio x la suya (y >= +min_delta), o (c) lleve
    >= idle_ms sin tocarse y ya no aparezca en el recalculo. Los huecos (max per_side por lado) se llenan con zonas nuevas sin
    solape, la mas cercana primero, pero NUNCA entre el precio y la zona mantenida mas cercana de ese lado (el piso/techo
    visible solo cambia por a/b/c). t_touch: {(desde, hasta): ms del ultimo toque}, se actualiza in situ."""
    kept: list[dict] = []
    for z in held:
        k = (z["desde"], z["hasta"])
        if len(hh) and ((np.asarray(ll) <= z["hasta"]) & (np.asarray(hh) >= z["desde"])).any():
            t_touch[k] = now
        buf = BREAK_BUF * (z["hasta"] - z["desde"])
        if c5 is not None and ((z["tipo"] == "soporte" and c5 < z["desde"] - buf) or (z["tipo"] == "resistencia" and c5 > z["hasta"] + buf)):
            continue
        riv = [y for y in fresh if _overlap(y, z)]
        otra = [y for y in riv if not z["desde"] <= (y["desde"] + y["hasta"]) / 2 <= z["hasta"]]   # centro dentro = misma zona
        if any(y["fuerza"] >= max(ratio * z["fuerza"], z["fuerza"] + min_delta) for y in otra):
            continue
        if not riv and now - t_touch.get(k, now) >= idle_ms:
            continue
        kept.append(z)
    ref = c5 if c5 is not None else 0.0
    mid = lambda x: (x["desde"] + x["hasta"]) / 2                                          # noqa: E731
    first = {}                                                 # zona mantenida mas cercana por lado
    for z in kept:
        if z["tipo"] not in first or abs(mid(z) - ref) < abs(mid(first[z["tipo"]]) - ref):
            first[z["tipo"]] = z
    for y in sorted(fresh, key=lambda x: abs(mid(x) - ref)):
        if sum(z["tipo"] == y["tipo"] for z in kept) >= per_side or any(_overlap(y, z) for z in kept):
            continue
        f0 = first.get(y["tipo"])
        if c5 is not None and f0 is not None and abs(mid(y) - ref) < abs(mid(f0) - ref):
            continue
        kept.append(y)
        t_touch[(y["desde"], y["hasta"])] = now
    keys = {(z["desde"], z["hasta"]) for z in kept}
    for k in [k for k in t_touch if k not in keys]:
        del t_touch[k]
    return sorted(kept, key=lambda x: x["desde"])


class MicroTracker:
    """Zonas 1m y 5m ESTABLES: ambas se recalculan solo al cerrar cada vela de 5m (no por tick ni por minuto) y se filtran
    con histeresis (hold_zones). Medicion antes/despues de cambios por hora: docs/research/niveles_v2.md."""

    def __init__(self) -> None:
        self.key: int | None = None
        self.t_last: int | None = None
        self.zones: dict[str, list] = {"1m": [], "5m": []}
        self.touch: dict[str, dict] = {"1m": {}, "5m": {}}

    def update(self, a1: dict, now_ms: int, absorb=None, liqs=None) -> dict:
        key = int(now_ms // BAR_MS)
        if self.key != key:
            self.key = key
            start = key * BAR_MS
            t = np.asarray(a1["t"], float)
            ok = t + MIN_MS <= start
            c5 = float(np.asarray(a1["c"], float)[ok][-1]) if ok.any() else None
            m = ok & (t >= (self.t_last if self.t_last is not None else start - BAR_MS))
            hh, ll = np.asarray(a1["h"], float)[m], np.asarray(a1["l"], float)[m]
            self.t_last = start
            for tf in TF_MIN:
                fresh = compute_tf(tf, a1, now_ms, absorb, liqs)
                self.zones[tf] = hold_zones(self.zones[tf], fresh, c5, hh, ll, int(now_ms), self.touch[tf])
        return dict(self.zones)
