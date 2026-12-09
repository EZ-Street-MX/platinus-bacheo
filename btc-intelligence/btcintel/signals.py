"""Combinación de evidencias en una señal por horizonte.

score = tanh( Σ w·d·s / 2.5 )   (d∈{−1,0,+1}, s∈[0,1], w peso del detector)
intensidad = round(100·|score|)  -> PUNTAJE HEURÍSTICO, NO ES PROBABILIDAD.
Una probabilidad solo se muestra si existe calibración fuera de muestra (backtest walk-forward) con n suficiente.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from .features import Evidence, Features, bar_evidence, swing_levels


def learned_model_for(weights, horizon, source):      # import diferido: learn importa este módulo (evita ciclo)
    from .learn import learned_model_for as f
    return f(weights, horizon, source)


def score_learned(evs, model):
    from .learn import score_learned as f
    return f(evs, model)

# horizonte -> temporalidad de velas (ms) y nº de velas que cubre el horizonte
HORIZON_TF: dict[str, int] = {"30s": 5_000, "1m": 15_000, "5m": 60_000, "15m": 300_000, "1h": 900_000,
                              "4h": 3_600_000, "1d": 14_400_000}
# Peso de los datos de microestructura por horizonte (el libro importa en segundos, el OI en horas)
MICRO_W: dict[str, dict[str, float]] = {
    "30s": {"book": 1.2, "walls": 1.0, "big": 1.2, "liq": 1.2, "oi": 0.0, "fund": 0.0},
    "1m": {"book": 1.0, "walls": 1.0, "big": 1.0, "liq": 1.2, "oi": 0.3, "fund": 0.0},
    "5m": {"book": 0.5, "walls": 0.8, "big": 0.7, "liq": 1.0, "oi": 0.8, "fund": 0.3},
    "15m": {"book": 0.0, "walls": 0.5, "big": 0.4, "liq": 0.8, "oi": 1.0, "fund": 0.5},
    "1h": {"book": 0.0, "walls": 0.3, "big": 0.0, "liq": 0.5, "oi": 1.0, "fund": 0.8},
    # 4h/1d: la microestructura casi no importa; funding / OI / posicionamiento pesan algo más
    "4h": {"book": 0.0, "walls": 0.1, "big": 0.0, "liq": 0.3, "oi": 1.0, "fund": 1.0},
    "1d": {"book": 0.0, "walls": 0.0, "big": 0.0, "liq": 0.2, "oi": 1.0, "fund": 1.2},
}
# Evidencias de contexto adicionales (extras.py): peso 0 en TODOS los horizontes hasta que `learn --from-db` las valide con
# datos reales grabados. Con peso 0 no se añaden al score ni a las listas pro/contra; solo se graban y se muestran en el panel.
for _w in MICRO_W.values():
    _w.update({"ls": 0.0, "taker": 0.0, "basis": 0.0, "spot": 0.0, "prem": 0.0})
BIAS_T = 0.15
MIXTA_RATIO = 0.6      # contra >= 60 % de lo a favor (peso x fuerza): señal mixta -> neutral


def combine(evs: list[Evidence]) -> float:
    return math.tanh(sum(e.weight * e.direction * e.strength for e in evs) / 2.5)


def load_calibration(path: Path) -> dict:
    try:
        j = json.loads(Path(path).read_text())
        return j if isinstance(j, dict) else {}
    except (OSError, ValueError):
        return {}


def calibrated_rate(cal: dict, horizon: str, intensity: int) -> dict | None:
    """Tasa de acierto histórica FUERA DE MUESTRA del bucket de intensidad (si n >= 100)."""
    buckets = cal.get("direction_hit", {}).get(horizon, [])
    for b in buckets:
        if b["lo"] <= intensity < b["hi"] and b["n"] >= 100:
            return b
    return None


_REG_CACHE: dict = {}


def build_signal(horizon: str, f: Features | None, micro: list[Evidence], extra_levels: dict | None = None,
                 cal: dict | None = None, learned: dict | None = None, source: str = "real",
                 regime_w: dict | None = None) -> dict:
    """`learned` = contenido de data/weights.json. Se usa el modelo aprendido SOLO si learn.learned_model_for lo autoriza
    (fuente real, pesos de datos reales y "usar": true en ese horizonte, es decir, validado fuera de muestra);
    si no, el cálculo es idéntico al de reglas.
    Con modelo: REEMPLAZA el score por score_learned (2·(p−0.5)), no se promedia, porque lo validado fuera de muestra es
    exactamente ese predictor y su umbral (|p−0.5| >= umbral => sesgo si |score| >= 2·umbral); promediar con las reglas daría
    un predictor no validado. Las evidencias siguen listadas (pro/contra) y el sesgo usa el umbral validado en vez de BIAS_T.
    La calibración por intensidad (de reglas) no aplica a este score y se omite."""
    mdl = learned_model_for(learned, horizon, source)
    base = {"horizon": horizon, "tf_ms": HORIZON_TF[horizon], "modelo": "reglas"}
    if f is None or len(f) < 40 or np.isnan(f.atr[-1]):
        n = 0 if f is None else len(f)
        return {**base, "phase": "calentando", "bias": "neutral", "score": 0.0, "intensity": 0,
                "pro": [], "contra": [], "context": [], "explanation": f"Reuniendo datos ({n}/40 velas).",
                "levels": {"supports": [], "resistances": []}, "stop": None, "invalidation": None}
    i = len(f) - 1
    c = f.a["c"]
    price, A = float(c[i]), float(f.atr[i])
    from .regime import adjust, classify          # import diferido (regime importa features)
    t_arr = f.a.get("t")
    key = (horizon, int(t_arr[-2]) if t_arr is not None and len(t_arr) > 1 else i)
    reg = _REG_CACHE.get(horizon)
    if reg is None or reg[0] != key:          # el régimen solo cambia al cerrar vela: se recalcula 1 vez por vela
        reg = (key, classify({k: v[:-1] for k, v in f.a.items()} if len(c) > 1 else f.a))
        _REG_CACHE[horizon] = reg
    reg = reg[1]
    base["regime"] = reg["regime"]
    # Pesos por régimen: identidad salvo que data/regime_weights.json esté validado con datos reales y la fuente sea real
    evs = bar_evidence(f, i)
    if source == "real":
        evs = adjust(evs, reg["regime"], regime_w, horizon)
    evs = evs + micro
    score = combine(evs)
    bias_t = BIAS_T
    if mdl is not None:
        score = score_learned(evs, mdl)
        bias_t = 2.0 * float(mdl.get("umbral", 1.0))
        base["modelo"] = "aprendido"
    d = 1 if score > bias_t else -1 if score < -bias_t else 0
    mixta = False
    if d and mdl is None:            # evidencias casi parejas a ambos lados: no es "alcista"/"bajista" sino mixta (neutral)
        m_pro = sum(e.weight * e.strength for e in evs if e.direction == d)
        m_con = sum(e.weight * e.strength for e in evs if e.direction == -d)
        if m_con >= MIXTA_RATIO * m_pro:
            d, mixta = 0, True
    bias = {1: "alcista", -1: "bajista", 0: "neutral"}[d]
    pro = [e for e in evs if d and e.direction == d]
    contra = [e for e in evs if d and e.direction == -d]
    ctx = [e for e in evs if e.direction == 0 or not d]
    if mixta:                      # se conservan a la vista las dos listas, separadas por lado
        pro = [e for e in evs if e.direction == 1]
        contra = [e for e in evs if e.direction == -1]
        ctx = [e for e in evs if e.direction == 0]
    # ¿Movimiento ya iniciado o anticipación?
    n_h = 6
    moved = (price - float(c[i - n_h])) / A
    started = any(e.kind == "confirma" and e.key in ("ruptura", "cascada_liquidaciones") for e in pro) or moved * d >= 1.5
    if d == 0:
        phase = "neutral"
    elif started:
        phase = "en_curso"
    else:
        ant = sum(e.weight * e.strength for e in pro if e.kind == "anticipa")
        conf = sum(e.weight * e.strength for e in pro if e.kind == "confirma")
        phase = "anticipacion" if ant >= conf else "formandose"
    sup, res = swing_levels(f, i)
    vw = float(f.vwap[i])
    (sup if vw < price else res).append(vw)
    if extra_levels:
        sup += extra_levels.get("supports", [])
        res += extra_levels.get("resistances", [])
    sup = sorted({round(s, 1) for s in sup if s < price and price - s <= 6 * A}, reverse=True)[:4]
    res = sorted({round(r, 1) for r in res if r > price and r - price <= 6 * A})[:4]
    stop = inval = None
    if d == 1:
        inval = sup[0] if sup and price - sup[0] <= 3 * A else price - A
        dist = min(max(price - inval + 0.25 * A, 0.75 * A), 3 * A)
        stop = price - dist
    elif d == -1:
        inval = res[0] if res and res[0] - price <= 3 * A else price + A
        dist = min(max(inval - price + 0.25 * A, 0.75 * A), 3 * A)
        stop = price + dist
    intensity = int(round(abs(score) * 100))
    sig = {**base, "mixta": mixta, "phase": phase, "bias": bias, "score": round(score, 3), "intensity": intensity,
           "price": price, "atr": round(A, 2), "atr_pct": round(A / price * 100, 4),
           "moved_atr": round(moved, 2),
           "pro": [e.as_dict() for e in sorted(pro, key=lambda e: -e.weight * e.strength)],
           "contra": [e.as_dict() for e in sorted(contra, key=lambda e: -e.weight * e.strength)],
           "context": [e.as_dict() for e in ctx],
           "levels": {"supports": sup, "resistances": res},
           "stop": round(stop, 1) if stop else None, "invalidation": round(inval, 1) if inval else None,
           "calibrated": calibrated_rate(cal or {}, horizon, intensity) if mdl is None else None}
    sig["explanation"] = explain(sig)
    return sig


PHASE_TXT = {
    "en_curso": "El movimiento YA COMENZÓ (detección, no anticipación).",
    "anticipacion": "Señales tempranas: el precio todavía no se ha movido en esa dirección.",
    "formandose": "La presión se está formando, con confirmación parcial del precio.",
    "neutral": "Sin ventaja clara: las evidencias se compensan o son débiles.",
}


def explain(s: dict) -> str:
    if s["bias"] == "neutral":
        txt = PHASE_TXT["neutral"]
        if s.get("mixta"):
            a = max(s["pro"], key=lambda e: e["weight"] * e["strength"], default=None) if s["pro"] else None
            b = max(s["contra"], key=lambda e: e["weight"] * e["strength"], default=None) if s["contra"] else None
            txt = "Señales mixtas: " + " ".join(x for x in (f"A favor (alcista): {a['text']}" if a else "",
                                                           f"En contra (bajista): {b['text']}" if b else "") if x)
        if any(e["key"] == "compresion_volatilidad" for e in s["context"]):
            txt += " La volatilidad está comprimida: vigila una ruptura fuerte en cualquier sentido."
        return txt
    lead = s["pro"][0]["text"] if s["pro"] else ""
    txt = f"Sesgo {s['bias']} ({s['intensity']}/100, puntaje no probabilístico). {PHASE_TXT[s['phase']]} {lead}"
    if s["contra"]:
        txt += f" En contra: {s['contra'][0]['text']}"
    if s["invalidation"]:
        txt += f" La idea se invalida si el precio {'cierra bajo' if s['bias'] == 'alcista' else 'cierra sobre'} {s['invalidation']:,.0f}."
    return txt
