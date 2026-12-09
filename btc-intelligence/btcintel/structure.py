"""Estructura de mercado por temporalidad (swings, HH/HL/LH/LL, BOS, CHoCH, zonas oferta/demanda, FVG). Todo CAUSAL.

- Un pivote (swing) en la vela i solo se CONFIRMA en la vela i+n (n velas a cada lado); el evento se fecha en i+n.
- BOS: cierre más allá del último swing en la dirección de la tendencia vigente. CHoCH: cierre más allá del último
  swing CONTRARIO a la tendencia vigente (primer indicio de giro). Cada nivel se rompe una sola vez.
- Zona: vela de origen del impulso que rompió estructura (demanda = última vela bajista antes del swing bajo que
  originó la ruptura alcista; oferta, simétrica). Se invalida (mitigada) si un cierre la atraviesa.
- FVG (3 velas): alcista si low[k] > high[k-2]; bajista si high[k] < low[k-2]. Se conoce al cierre de k; "relleno"
  cuando el precio vuelve a cruzar todo el hueco.
Sin LLM ni datos externos. Las evidencias salen con peso 0 hasta que el backtest (backtest/structure_bt.py) lo justifique.
"""
from __future__ import annotations

import numpy as np

from .features import Evidence

N_SWING = 3
TFS = ("5m", "15m", "1h", "4h")


def resample(a: dict[str, np.ndarray], k: int) -> dict[str, np.ndarray]:
    """Agrupa k velas consecutivas (desde la primera); descarta el grupo final incompleto."""
    m = (len(a["c"]) // k) * k
    if m == 0:
        return {x: np.array([]) for x in ("t", "o", "h", "l", "c", "v", "bv")}
    r = lambda x: np.asarray(a[x][:m]).reshape(-1, k)
    return {"t": r("t")[:, 0], "o": r("o")[:, 0], "h": r("h").max(1), "l": r("l").min(1), "c": r("c")[:, -1],
            "v": r("v").sum(1), "bv": r("bv").sum(1) if "bv" in a else np.zeros(m // k)}


def fvgs(a: dict[str, np.ndarray]) -> list[dict]:
    """Todos los FVG con su estado (relleno True/False) calculado con las velas disponibles."""
    h, l = a["h"], a["l"]
    out: list[dict] = []
    for k in range(2, len(h)):
        if l[k] > h[k - 2]:
            out.append({"dir": 1, "lo": float(h[k - 2]), "hi": float(l[k]), "idx": k, "relleno": False})
        elif h[k] < l[k - 2]:
            out.append({"dir": -1, "lo": float(h[k]), "hi": float(l[k - 2]), "idx": k, "relleno": False})
    for g in out:
        seg = l[g["idx"] + 1:] if g["dir"] == 1 else h[g["idx"] + 1:]
        if len(seg) and ((g["dir"] == 1 and seg.min() <= g["lo"]) or (g["dir"] == -1 and seg.max() >= g["hi"])):
            g["relleno"] = True
    return out


def scan(a: dict[str, np.ndarray], n: int = N_SWING) -> dict:
    """Recorrido secuencial. Devuelve trend por vela (conocido al cierre), swings, secuencia, eventos y zonas."""
    o, h, l, c = a["o"], a["h"], a["l"], a["c"]
    N = len(c)
    trend = np.zeros(N, dtype=int)
    swings: list[dict] = []        # {"idx","conf","tipo":"H"|"L","precio","etq"}
    events: list[dict] = []
    zones: list[dict] = []
    tr = 0
    hi = lo = None                 # último swing alto/bajo aún sin romper: (idx, precio)
    last_h = last_l = None         # precios del swing anterior (para etiquetar HH/LH, HL/LL)
    for j in range(N):
        i = j - n
        if i >= n:
            if h[i] > h[i - n:i].max() and h[i] >= h[i + 1:j + 1].max():
                etq = "HH" if last_h is not None and h[i] > last_h else ("LH" if last_h is not None else "H")
                swings.append({"idx": i, "conf": j, "tipo": "H", "precio": float(h[i]), "etq": etq})
                last_h, hi = float(h[i]), (i, float(h[i]))
            if l[i] < l[i - n:i].min() and l[i] <= l[i + 1:j + 1].min():
                etq = "LL" if last_l is not None and l[i] < last_l else ("HL" if last_l is not None else "L")
                swings.append({"idx": i, "conf": j, "tipo": "L", "precio": float(l[i]), "etq": etq})
                last_l, lo = float(l[i]), (i, float(l[i]))
        if hi is not None and c[j] > hi[1]:
            ev = "CHoCH" if tr < 0 else "BOS"
            events.append({"idx": j, "tipo": ev, "dir": 1, "nivel": hi[1]})
            if lo is not None:
                b = _origin(o, c, lo[0], hi[0], bearish=True)
                zones.append({"dir": 1, "lo": float(l[b]), "hi": float(h[b]), "idx": b, "conf": j, "mitigada": False})
            tr, hi = 1, None
        elif lo is not None and c[j] < lo[1]:
            ev = "CHoCH" if tr > 0 else "BOS"
            events.append({"idx": j, "tipo": ev, "dir": -1, "nivel": lo[1]})
            if hi is not None:
                b = _origin(o, c, hi[0], lo[0], bearish=False)
                zones.append({"dir": -1, "lo": float(l[b]), "hi": float(h[b]), "idx": b, "conf": j, "mitigada": False})
            tr, lo = -1, None
        for z in zones:
            if not z["mitigada"] and j > z["conf"] and ((z["dir"] == 1 and c[j] < z["lo"]) or (z["dir"] == -1 and c[j] > z["hi"])):
                z["mitigada"] = True
        trend[j] = tr
    return {"trend": trend, "swings": swings, "events": events, "zones": zones}


def _origin(o, c, a_idx: int, b_idx: int, bearish: bool) -> int:
    """Vela de origen: la última vela de color contrario (bajista para demanda) en [a_idx, b_idx]; si no hay, a_idx.
    Para demanda a_idx = swing bajo; para oferta a_idx = swing alto."""
    lo_i, hi_i = min(a_idx, b_idx), max(a_idx, b_idx)
    for k in range(hi_i, lo_i - 1, -1):
        if (c[k] < o[k]) == bearish and c[k] != o[k]:
            return k
    return a_idx


def analyze(a: dict[str, np.ndarray], n: int = N_SWING) -> dict:
    """{"trend": "alcista|bajista|rango", "last_event", "zones": [vigentes], "fvg": [sin rellenar], ...}"""
    if len(a["c"]) < 2 * n + 2:
        return {"trend": "rango", "last_event": None, "zones": [], "fvg": [], "secuencia": []}
    s = scan(a, n)
    t = int(s["trend"][-1])
    ev = s["events"][-1] if s["events"] else None
    return {"trend": {1: "alcista", -1: "bajista", 0: "rango"}[t],
            "last_event": ({"tipo": ev["tipo"], "dir": ev["dir"], "idx": ev["idx"]} if ev else None),
            "zones": [z for z in s["zones"] if not z["mitigada"]][-4:],
            "fvg": [g for g in fvgs(a) if not g["relleno"]][-6:],
            "secuencia": [w["etq"] for w in s["swings"][-6:]]}


def mtf(series_by_tf: dict[str, dict[str, np.ndarray]], n: int = N_SWING) -> dict:
    """series_by_tf: p.ej. {"5m":…, "15m":…, "1h":…}; si falta "4h" y hay "1h", se deriva (4 velas de 1h)."""
    s = dict(series_by_tf)
    if "4h" not in s and "1h" in s:
        s["4h"] = resample(s["1h"], 4)
    por_tf = {tf: analyze(s[tf], n) for tf in TFS if tf in s}
    sg = [{"alcista": 1, "bajista": -1, "rango": 0}[r["trend"]] for r in por_tf.values()]
    acuerdo = float(np.mean(sg)) if sg else 0.0
    d = int(np.sign(acuerdo))
    return {"por_tf": por_tf, "acuerdo": round(acuerdo, 3),
            "direccion": {1: "alcista", -1: "bajista", 0: "rango"}[d],
            "alineadas": bool(sg) and all(x == sg[0] for x in sg) and sg[0] != 0}


def evidences(m: dict, weight: float = 0.0) -> list[Evidence]:
    """Evidencias 'estructura_*' (confirma/contexto, peso 0 por defecto: no suman al puntaje hasta validar)."""
    out: list[Evidence] = []
    ac = m["acuerdo"]
    if ac:
        out.append(Evidence("estructura_acuerdo", 1 if ac > 0 else -1, min(1.0, abs(ac)), "confirma",
                            f"Estructura {m['direccion']} en {sum(1 for r in m['por_tf'].values() if r['trend'] == m['direccion'])}"
                            f" de {len(m['por_tf'])} temporalidades", weight))
    for tf, r in m["por_tf"].items():
        e = r["last_event"]
        if e and e["tipo"] == "CHoCH":
            out.append(Evidence("estructura_choch", e["dir"], 0.5, "contexto", f"Cambio de carácter en {tf}", weight))
        for z in r["zones"][-1:]:
            out.append(Evidence("estructura_zona", z["dir"], 0.3, "contexto",
                                f"Zona de {'demanda' if z['dir'] > 0 else 'oferta'} vigente en {tf}", weight))
        for g in r["fvg"][-1:]:
            out.append(Evidence("estructura_fvg", g["dir"], 0.3, "contexto", f"FVG sin rellenar en {tf}", weight))
    return out
