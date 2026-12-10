"""Botón "Analizar ahora": plan CONCRETO de scalping 1m/5m calculado en el momento (sin esperar cierre de 15 m ni dwell).

Siempre devuelve un plan (nunca solo "esperar"):
  - con inclinación (|puntaje| >= UMBRAL_INCL): plan direccional LONG/SHORT;
  - sin inclinación: plan CONDICIONAL de dos lados con niveles concretos (rompe y cierra 5m / pierde).
Niveles: zonas micro 1m/5m (micro_levels), ATR 5m, nivel clave y cuantil 50 % del rango 1h (rangecast, solo si está validado).
La inclinación (puntaje = mezcla de sesgo y flujo) NO es una probabilidad y NO tiene ventaja comprobada
(docs/research/confirmacion.md): el plan acota el riesgo, no predice. La única probabilidad mostrada es la calibrada de rangecast.
El R:R / "vale" del plan se CONGELA al crearlo (no cambia con el precio); `seguir` añade a cada escenario vivo
`desde_aqui` (con el precio actual: cuánto ganarías en obj. 1 / perderías en el stop y el R:R neto restante) para no engañar.
Puro y determinista: mismas entradas -> mismo plan. Solo numpy-free (listas/dicts).
"""
from __future__ import annotations

import time

VIDA_PLAN_MIN = 60                # vida típica del plan (stop ~1-3 ATR 5m, objetivo en ~1 h); expira a las 4 h en feedback
HORIZ_CALIBRADOS = (15, 60, 240)   # horizontes (min) de btcintel/validated/primer_paso.json

UMBRAL_INCL = 0.05          # |puntaje| por debajo: sin inclinación -> plan condicional de dos lados
FUERZA = ((0.45, "fuerte"), (0.20, "media"), (0.0, "débil"))
W_SESGO, W_FLUJO = 0.6, 0.4
STOP_MIN_ATR, STOP_MAX_ATR, STOP_FALLBACK_ATR = 1.0, 3.0, 1.5
STOP_MARGEN_ATR = 0.25      # el stop va un poco detrás del borde lejano de la zona
LIMITE_MAX_ATR = 1.5        # una zona más lejos que esto: entrada a mercado
TP1_MIN_R = 0.8             # recorrido mínimo del objetivo 1 (múltiplos del riesgo)
TP_ATR_FALLBACK = 1.5       # sin zona/nivel: objetivo = entrada ± 1.5 × riesgo (se etiqueta como tal)
AVISO = ("Las señales de dirección no tienen ventaja comprobada (docs/research/confirmacion.md): "
         "este plan limita el riesgo, no predice.")


# --- guarda "cuchillo / impulso en contra" (docs/research/guarda_impulso.md; parámetros elegidos con datos < 2026-06) ---
IMP_VENTANAS = (30, 60, 90)   # minutos: movimiento desde el cierre 1m de hace w min hasta el precio actual
IMP_K = 2.0                   # |movimiento| >= IMP_K x sigma(w) en contra del lado propuesto -> no entrar a favor del sesgo
IMP_RACHA = 99                # cierres 5m seguidos en contra (99 = desactivado; ver research)
IMP_ROTO_VELAS = 12           # velas 5m (1 h) en que un soporte/resistencia cuenta como "recién roto"
IMP_PISO_VELAS = 24           # velas 5m previas a esa hora con las que se mide el piso/techo previo
IMP_SOLO_MERCADO = False
IMP_ROTO_ACTIVO = True        # soporte/resistencia recién roto en contra + movimiento >= IMP_K_ROTO sigma -> bloquea
IMP_K_ROTO = 1.5              # (roto solo, sin movimiento, ocurre en ~72 % de los planes: no discrimina)
IMP_EMA_ACTIVO = False        # precio y EMA9/21 en contra en 5m y 15m -> bloquea      # True: la guarda solo bloquea entradas a mercado (las límite pasan)


VALE_SI, VALE_JUSTO = 1.2, 0.8   # R:R neto (tras comisiones): >= 1.2 "sí", >= 0.8 "justo", menos "no"


# --- modo scalping (por defecto; docs/research/scalping.md; parámetros elegidos con datos < 2026-06) ---
# Unidad: sigma15 = sigma log a 15 min de primer_paso.sigma_horizonte (sin ella: realizada 1m x sqrt(15); sin velas: ATR 5m / 0.73).
MODO_PLAN = "scalp"           # "scalp" (vida 30 min, objetivo dentro del rango de 15 min) | "hora" (plan previo, ~1 h, caduca a 4 h)
SCALP_VIDA_MIN = 30           # el plan caduca a los 30 min (seguir + feedback): sin activarse, o abierto sin tocar nada -> salir
SCALP_TP_MAX_SIG = 2.0        # objetivo 1 como máximo a k x sigma15 (rango esperado de 15 min); si la zona micro está antes, en la zona
SCALP_COLCHON_SIG = 0.5       # stop = borde lejano de la zona que justifica la entrada + colchón en sigma15
SCALP_STOP_MIN_SIG = 0.3      # riesgo mínimo (ruido de 15 min)
SCALP_STOP_MAX_SIG = 2.0      # zona más lejos que esto: stop a SCALP_STOP_FB_SIG (no se apoya en ella)
SCALP_STOP_FB_SIG = 1.0
SCALP_TP_MIN_SIG = 0.3        # objetivo mínimo (zonas más cerca se saltan)
SCALP_COSTO_BPS = 12.0        # 0.06 %/lado taker -> 0.12 % ida y vuelta (mínimo; si engine pasa más, se usa lo de engine)
SCALP_RR_MIN = 1.0            # R:R neto tras costos < 1 -> NO ENTRES
SCALP_ATR_A_SIG = 0.73        # mediana ATR5 / sigma15 (primer_paso.md v2); solo respaldo sin sigma ni velas
# Cifras MEDIDAS en el periodo de confirmación (docs/research/scalping.md); None = aún sin medir (la web no las muestra).
HISTORIAL_SCALP: dict | None = {   # test 2026-06..2026-11, BTCUSDT 1m, planes con instrucción de entrar (no NO ENTRES)
    "toca_obj1_pct": 13.0, "stop_pct": 33.4, "caduca_pct": 53.6, "exp_r_neta": -0.316, "n": 940,
    "periodo": "2026 (jun-nov)", "vida_min": SCALP_VIDA_MIN, "no_entres_pct": 94.6, "minutos_mediana": 19.0,
    "fuente": "docs/research/scalping.md"}


def vale_de(rr: float) -> str:
    return "sí" if rr >= VALE_SI else "justo" if rr >= VALE_JUSTO else "no"


def _m(e: dict, clave: str, pct: float) -> str:
    """Monto en dólares si hay tamaño calculado; si no, el porcentaje del precio de entrada."""
    t = e.get("tamano")
    v = t.get(clave) if isinstance(t, dict) and t.get("ok") else None
    return f"~${abs(v):,.0f}" if v is not None and abs(v) >= 0.5 else (f"~${abs(v):,.2f}" if v is not None else f"~{abs(pct):.2f} %")


def _frase_lado(e: dict, ahora_txt: bool = True) -> str:
    """Instrucción en lenguaje llano de un escenario: qué hacer, cuándo salir (stop) y dónde tomar ganancia."""
    d, ent = e["dir"], e["entry"]
    pc = lambda v: (v / ent - 1) * 100                                                          # noqa: E731
    sale = "sube" if d < 0 else "baja"
    sal = f"Sal si {sale} a ${e['stop']:,.0f} (pierdes {_m(e, 'perdida_usdt', pc(e['stop']))})."
    gan = (f"Toma ganancia en ${e['tp1']:,.0f} (ganas {_m(e, 'ganancia_tp1_usdt', pc(e['tp1']))}) "
           f"o ${e['tp2']:,.0f} (ganas {_m(e, 'ganancia_tp2_usdt', pc(e['tp2']))}).")
    return f"{sal} {gan}"


def _frase(out: dict) -> str:
    escs = out["escenarios"]
    if out["modo"] == "direccional":
        e = escs[0]
        acc = "COMPRAR (LONG)" if e["dir"] > 0 else "VENDER (SHORT)"
        cuando = (f"si el precio {'baja' if e['dir'] > 0 else 'sube'} a ${e['entry']:,.0f}" if e["tipo"] == "límite"
                  else f"ahora, cerca de ${e['entry']:,.0f}")
        return f"{acc} {cuando}. {_frase_lado(e)}"
    lg = next(e for e in escs if e["dir"] > 0)
    sh = next(e for e in escs if e["dir"] < 0)
    pre = (out.get("guarda") or {}).get("frase")
    return (f"{pre + ' ' if pre else ''}Espera: si cierra arriba de ${lg['trigger']:,.0f} → comprar; si cae abajo de ${sh['trigger']:,.0f} → vender. "
            f"Si compras: {_frase_lado(lg)} Si vendes: {_frase_lado(sh)}")


def _fuertes(zonas: list[dict], px: float, up, dn) -> dict:
    """Soporte/resistencia fuertes más cercanos: zonas nivel 1; si no hay, el nivel clave del contexto."""
    f1 = [z for z in zonas if z.get("nivel") == 1]
    s = max((z for z in f1 if z["hasta"] < px), key=lambda z: z["hasta"], default=None)
    r = min((z for z in f1 if z["desde"] > px), key=lambda z: z["desde"], default=None)
    ks = max((p for p, w in dn if w == "nivel clave"), default=None)
    kr = min((p for p, w in up if w == "nivel clave"), default=None)
    return {"soporte": round(s["hasta"], 1) if s else (round(ks, 1) if ks else None),
            "resistencia": round(r["desde"], 1) if r else (round(kr, 1) if kr else None)}


def componentes(direction: dict | None, flujo: dict | None) -> tuple[float | None, float | None]:
    """(sesgo, flujo) en [-1,1] o None si no hay dato."""
    out = []
    for x in (direction, flujo):
        try:
            v = float((x or {}).get("score"))
        except (TypeError, ValueError):
            v = None
        out.append(None if v is None or v != v else v)
    return out[0], out[1]


def puntaje(direction: dict | None, flujo: dict | None, pesos: tuple[float, float] | None = None) -> float:
    """Mezcla de sesgo (bias.score, [-1,1]) y flujo (orderflow.score, [-1,1]); solo las fuentes disponibles."""
    s = f = None
    try:
        s = float((direction or {}).get("score"))
    except (TypeError, ValueError):
        pass
    try:
        f = float((flujo or {}).get("score"))
    except (TypeError, ValueError):
        pass
    if s is not None and s != s:
        s = None
    if f is not None and f != f:
        f = None
    if s is None and f is None:
        return 0.0
    if s is None:
        return f
    if f is None:
        return s
    w = pesos or (W_SESGO, W_FLUJO)
    return w[0] * s + w[1] * f


def fuerza_de(sc: float) -> str:
    a = abs(sc)
    return next(n for t, n in FUERZA if a >= t)


def _zonas(micro: dict | None) -> list[dict]:
    """Zonas 1m+5m en una sola lista (la 5m manda si se superponen)."""
    out: list[dict] = []
    for tf in ("5m", "1m"):
        for z in (micro or {}).get(tf, []) or []:
            if all(z["desde"] >= y["hasta"] or z["hasta"] <= y["desde"] for y in out):
                out.append({**z, "tf": tf})
    return out


def _ref(z: dict) -> str:
    return f"zona {z['tf']} {z['desde']:,.0f}-{z['hasta']:,.0f}" + (f" ({'+'.join(z['razones'][:2])})" if z.get("razones") else "")


def lado(d: int, entry: float, zonas: list[dict], atr: float, costo_bps: float, ref: dict | None = None,
         extras: list[tuple[float, str]] | None = None, tipo: str = "mercado") -> dict:
    """Stop / objetivos de un lado (d=+1 LONG, -1 SHORT) desde `entry`.
    ref: zona detrás de la cual va el stop (por defecto la zona a favor más cercana). extras: niveles (precio, etiqueta) para obj. 2."""
    cost = entry * costo_bps / 1e4
    # --- stop: detrás del borde lejano de la zona de soporte (LONG) / resistencia (SHORT), mínimo 1 ATR 5m, máximo 3 ATR
    if ref is None:
        pro = [z for z in zonas if (z["hasta"] <= entry + 1e-9 if d > 0 else z["desde"] >= entry - 1e-9)]
        ref = min(pro, key=lambda z: abs(entry - (z["hasta"] if d > 0 else z["desde"])), default=None)
    min_r = max(STOP_MIN_ATR * atr, 2 * cost)
    stop_why = "distancia mínima por el ruido normal del precio"
    stop = entry - d * min_r
    if ref is not None:
        far = (ref["desde"] - STOP_MARGEN_ATR * atr) if d > 0 else (ref["hasta"] + STOP_MARGEN_ATR * atr)
        r = d * (entry - far)
        if r > min_r:
            if r <= STOP_MAX_ATR * atr:
                stop, stop_why = far, f"detrás de {_ref(ref)}"
            else:
                stop, stop_why = entry - d * STOP_FALLBACK_ATR * atr, "distancia por el ruido normal (la zona queda muy lejos)"
    risk = d * (entry - stop)
    # --- objetivo 1: siguiente zona micro en contra del lado, con recorrido mínimo
    tmin = max(TP1_MIN_R * risk, 2.5 * cost)
    ahead = [z for z in zonas if d * ((z["desde"] if d > 0 else z["hasta"]) - entry) >= tmin]
    ahead.sort(key=lambda z: d * ((z["desde"] if d > 0 else z["hasta"]) - entry))
    if ahead:
        z = ahead[0]
        tp1, tp1_why = (z["desde"] if d > 0 else z["hasta"]), f"antes de {_ref(z)}"
    else:
        tp1, tp1_why = entry + d * max(TP_ATR_FALLBACK * risk, tmin), f"{TP_ATR_FALLBACK:g}× el riesgo (sin zona micro más adelante)"
    # --- objetivo 2: nivel clave o cuantil 50 % del rango 1h más cercano más allá del objetivo 1
    cand = sorted([(p, w) for p, w in (extras or []) if p and d * (p - tp1) >= 0.25 * risk], key=lambda x: d * (x[0] - tp1))
    if cand:
        tp2, tp2_why = cand[0]
    else:
        tp2, tp2_why = tp1 + d * max(risk, 0.5 * abs(tp1 - entry)), "extensión (sin nivel clave ni cuantil validado más allá)"
    rr = lambda t: round((d * (t - entry) - cost) / (risk + cost), 2)          # noqa: E731 — R:R NETO (costos ida y vuelta)
    return {"dir": d, "dir_name": "LONG" if d > 0 else "SHORT", "tipo": tipo, "entry": round(entry, 1), "stop": round(stop, 1),
            "tp1": round(tp1, 1), "tp2": round(tp2, 1), "rr1": rr(tp1), "rr2": rr(tp2), "riesgo": round(risk, 1),
            "riesgo_pct": round(risk / entry * 100, 3), "costo_pct": round(costo_bps / 100, 3),
            "stop_reason": stop_why, "tp_reasons": [tp1_why, tp2_why]}


def lado_scalp(d: int, entry: float, zonas: list[dict], sig: float, costo_bps: float, ref: dict | None = None,
               extras: list[tuple[float, str]] | None = None, tipo: str = "mercado") -> dict:
    """Modo scalping (vida SCALP_VIDA_MIN): sig = sigma15 en precio (entry * sigma log 15 min).
    Stop: borde lejano de la zona micro que justifica la entrada + SCALP_COLCHON_SIG x sig (riesgo entre STOP_MIN y STOP_MAX sig;
    sin zona o zona demasiado lejos: SCALP_STOP_FB_SIG x sig). Objetivo 1: zona micro más cercana en la dirección del plan si cae
    dentro del rango esperado de 15 min (<= SCALP_TP_MAX_SIG x sig); si no, el borde de ese rango. Obj. 2: siguiente zona/nivel
    dentro del rango de 30 min (vida del plan); si no, extensión. Costos: max(costo_bps, SCALP_COSTO_BPS) ida y vuelta."""
    cb = max(float(costo_bps), SCALP_COSTO_BPS)
    cost = entry * cb / 1e4
    if ref is None:
        pro = [z for z in zonas if (z["hasta"] <= entry + 1e-9 if d > 0 else z["desde"] >= entry - 1e-9)]
        ref = min(pro, key=lambda z: abs(entry - (z["hasta"] if d > 0 else z["desde"])), default=None)
    min_r = max(SCALP_STOP_MIN_SIG * sig, cost)
    r, stop_why = max(SCALP_STOP_FB_SIG * sig, min_r), "ruido normal de 15 min (sin zona micro que lo respalde)"
    if ref is not None:
        far = (ref["desde"] - SCALP_COLCHON_SIG * sig) if d > 0 else (ref["hasta"] + SCALP_COLCHON_SIG * sig)
        rz = max(d * (entry - far), min_r)
        if rz <= SCALP_STOP_MAX_SIG * sig:
            r, stop_why = rz, f"detrás de {_ref(ref)} + colchón {SCALP_COLCHON_SIG:g}σ15"
        else:
            stop_why = "ruido normal de 15 min (la zona queda muy lejos)"
    stop, risk = entry - d * r, r
    cap, tmin = SCALP_TP_MAX_SIG * sig, max(SCALP_TP_MIN_SIG * sig, 1.5 * cost)
    near = lambda z: d * ((z["desde"] if d > 0 else z["hasta"]) - entry)          # noqa: E731
    ahead = sorted((z for z in zonas if near(z) >= tmin), key=near)
    if ahead and near(ahead[0]) <= cap:
        tp1, tp1_why = entry + d * near(ahead[0]), f"antes de {_ref(ahead[0])} (dentro del rango esperado de 15 min)"
    else:
        dist = max(cap, tmin)
        tp1, tp1_why = entry + d * dist, (f"borde del rango esperado de 15 min ({SCALP_TP_MAX_SIG:g}σ15)" if dist == cap
                                          else "mínimo para cubrir costos (fuera del rango esperado de 15 min)")
    cap2 = cap * 2 ** 0.5
    cand = sorted([(entry + d * near(z), _ref(z)) for z in zonas if near(z) >= d * (tp1 - entry) + 0.25 * sig] +
                  [(p, w) for p, w in (extras or []) if p and d * (p - tp1) >= 0.25 * sig], key=lambda x: d * (x[0] - entry))
    if cand and d * (cand[0][0] - entry) <= cap2:
        tp2, tp2_why = cand[0][0], f"antes de {cand[0][1]}" if cand[0][1].startswith("zona") else cand[0][1]
    else:
        tp2, tp2_why = tp1 + d * 0.5 * abs(tp1 - entry), "extensión (sin zona ni nivel dentro del rango de 30 min)"
    rr = lambda t: round((d * (t - entry) - cost) / (risk + cost), 2)          # noqa: E731 — R:R NETO (costos ida y vuelta)
    return {"dir": d, "dir_name": "LONG" if d > 0 else "SHORT", "tipo": tipo, "entry": round(entry, 1), "stop": round(stop, 1),
            "tp1": round(tp1, 1), "tp2": round(tp2, 1), "rr1": rr(tp1), "rr2": rr(tp2), "riesgo": round(risk, 1),
            "riesgo_pct": round(risk / entry * 100, 3), "costo_pct": round(cb / 100, 3), "riesgo_sig": round(risk / sig, 2),
            "tp1_sig": round(abs(tp1 - entry) / sig, 2), "stop_reason": stop_why, "tp_reasons": [tp1_why, tp2_why]}


def sigma15(px: float, sigma_fn=None, velas: dict | None = None, atr: float | None = None) -> tuple[float, str]:
    """sigma log a 15 min y su fuente: primer_paso (HAR calibrado) > realizada 1m x sqrt(15) > ATR 5m / SCALP_ATR_A_SIG."""
    import math
    s = None
    if sigma_fn:
        try:
            s = sigma_fn(15)
        except Exception:  # noqa: BLE001
            s = None
    if s and s == s and s > 0:
        return float(s), "primer_paso"
    c = [float(x) for x in list((velas or {}).get("c", ()))[-1001:]]
    r = [math.log(c[i] / c[i - 1]) for i in range(1, len(c)) if c[i - 1] > 0 and c[i] > 0]
    if len(r) > 60:
        m = sum(r) / len(r)
        return math.sqrt(sum((x - m) ** 2 for x in r) / (len(r) - 1) * 15), "realizada 1m"
    return (atr or px * 0.001) / px / SCALP_ATR_A_SIG, "ATR 5m"


def _entrada(d: int, px: float, zonas: list[dict], atr: float) -> tuple[float, str, dict | None]:
    """Entrada a favor: límite en el borde de la zona micro (soporte LONG / resistencia SHORT) más cercana si está a <= 1.5 ATR; si no, mercado."""
    pro = [z for z in zonas if (z["hasta"] <= px if d > 0 else z["desde"] >= px)]
    if not pro:
        dentro = [z for z in zonas if z["desde"] <= px <= z["hasta"]]
        return px, "mercado", (dentro[0] if dentro else None)
    z = min(pro, key=lambda z: abs(px - (z["hasta"] if d > 0 else z["desde"])))
    edge = z["hasta"] if d > 0 else z["desde"]
    dist = abs(px - edge)
    if dist <= 0.25 * atr or dist > LIMITE_MAX_ATR * atr:
        return px, "mercado", (z if dist <= 0.25 * atr else None)
    return edge, "límite", z


def _agg5(t: list, o: list, h: list, l: list, c: list, m: int) -> dict:
    """Velas 1m CERRADAS -> velas de m min alineadas (solo grupos completos)."""
    out = {"t": [], "h": [], "l": [], "c": []}
    i, n = 0, len(t)
    while i < n:
        g = int(t[i]) // (m * 60_000)
        j = i
        while j < n and int(t[j]) // (m * 60_000) == g:
            j += 1
        if j - i == m:
            out["t"].append(g * m * 60_000); out["h"].append(max(h[i:j])); out["l"].append(min(l[i:j])); out["c"].append(c[j - 1])
        i = j
    return out


def _ema(x: list, n: int) -> float | None:
    if len(x) < n:
        return None
    a, e = 2 / (n + 1), x[0]
    for v in x[1:]:
        e += a * (v - e)
    return e


def impulso(velas: dict | None, px: float, sigma60: float | None = None, pisos: list[float] | None = None,
            techos: list[float] | None = None) -> dict | None:
    """Rasgos del movimiento reciente (solo velas 1m CERRADAS t,o,h,l,c; >= 100). None si no hay velas suficientes.
    z: {w: log(px / cierre de hace w min) / (sigma60 * sqrt(w/60))} (sigma60 de primer_paso; sin ella, realizada de las velas).
    racha: cierres 5m seguidos al alza (>0) o a la baja (<0). ema5/ema15: +1 si precio > EMA9 > EMA21, -1 si precio < EMA9 < EMA21.
    roto_abajo: piso (de `pisos` o el mínimo 5m de las 2 h previas a la última hora) que el último cierre 5m perdió habiendo cerrado
    en/encima de él en la última hora (el más cercano al precio); roto_arriba: espejo con `techos` / máximo previo."""
    import math
    if not velas or len(velas.get("c", ())) < 100 or not px:
        return None
    k = min(len(velas["c"]), 1500)
    t, o, h, l, c = ([float(x) for x in list(velas[q])[-k:]] for q in ("t", "o", "h", "l", "c"))
    sig, fuente = sigma60, "primer_paso"
    if not sig or sig != sig or sig <= 0:
        r = [math.log(c[i] / c[i - 1]) for i in range(max(1, len(c) - 1000), len(c)) if c[i - 1] > 0 and c[i] > 0]
        m = sum(r) / len(r) if r else 0.0
        sig = math.sqrt(sum((x - m) ** 2 for x in r) / max(1, len(r) - 1) * 60) if len(r) > 30 else None
        fuente = "realizada 1m"
    z = {}
    for w in IMP_VENTANAS:
        if len(c) > w and sig:
            z[w] = round(math.log(px / c[-1 - w]) / (sig * math.sqrt(w / 60)), 2)
    b5, b15 = _agg5(t, o, h, l, c, 5), _agg5(t, o, h, l, c, 15)
    c5 = b5["c"]
    racha = 0
    for i in range(len(c5) - 1, 0, -1):
        s = 1 if c5[i] > c5[i - 1] else -1 if c5[i] < c5[i - 1] else 0
        if s == 0 or (racha and s != (1 if racha > 0 else -1)):
            break
        racha += s

    def tend(cc):
        e9, e21 = _ema(cc[-60:], 9), _ema(cc[-60:], 21)
        if e9 is None or e21 is None:
            return 0
        return 1 if px > e9 > e21 else -1 if px < e9 < e21 else 0
    roto_ab = roto_ar = None
    R, P = IMP_ROTO_VELAS, IMP_PISO_VELAS
    if len(c5) > R + 2:
        last, prev = c5[-1], c5[-R - 1:-1]
        pi = [float(x) for x in (pisos or []) if x]
        te = [float(x) for x in (techos or []) if x]
        if len(b5["l"]) >= R + P:
            pi.append(min(b5["l"][-R - P:-R]))
            te.append(max(b5["h"][-R - P:-R]))
        ab = [x for x in pi if last < x <= max(prev)]           # perdido: antes cerró en/encima, ahora cierra debajo
        ar = [x for x in te if min(prev) <= x < last]
        roto_ab = round(min(ab), 1) if ab else None             # el más cercano al precio (el piso recién perdido)
        roto_ar = round(max(ar), 1) if ar else None
    return {"z": z, "sigma60": round(sig, 6) if sig else None, "sigma_fuente": fuente, "racha5": racha,
            "ema5": tend(c5), "ema15": tend(b15["c"]), "roto_abajo": roto_ab, "roto_arriba": roto_ar,
            "cierre5": round(c5[-1], 1) if c5 else None}


def guarda(imp: dict | None, d: int) -> list[str]:
    """Motivos (en llano) por los que NO conviene entrar en el lado d ahora (vacío = sin objeción). No predice: evita ir contra
    un impulso fuerte o tras romperse el soporte (LONG) / la resistencia (SHORT) que justificaba el lado."""
    if not imp or not d:
        return []
    mot = []
    zc = [(w, -d * v) for w, v in (imp.get("z") or {}).items()]
    w, zmax = max(zc, key=lambda x: x[1], default=(None, 0.0))
    if zmax >= IMP_K:
        mot.append(f"{'cae' if d > 0 else 'sube'} con fuerza ({zmax:.1f}× lo normal en {w} min)")
    if -d * (imp.get("racha5") or 0) >= IMP_RACHA:
        mot.append(f"{abs(imp['racha5'])} velas 5m {'rojas' if d > 0 else 'verdes'} seguidas")
    roto = imp.get("roto_abajo") if d > 0 else imp.get("roto_arriba")
    if roto and IMP_ROTO_ACTIVO and zmax >= IMP_K_ROTO:
        mot.append(f"{'rompió el piso' if d > 0 else 'rompió el techo'} ${roto:,.0f}")
    if IMP_EMA_ACTIVO and imp.get("ema5") == -d and imp.get("ema15") == -d:
        mot.append(f"medias 5m y 15m {'a la baja' if d > 0 else 'al alza'}")
    return mot


CAMBIO_RECIENTE_MIN = 30     # marca de "posible cambio" (snapshot["cambio"]) que cuenta como reciente


def _lado_de(x) -> int:
    """+1 / -1 / 0 desde dir numérica o texto (LONG/SHORT, alcista/bajista, sube/baja)."""
    if isinstance(x, (int, float)):
        return 1 if x > 0 else -1 if x < 0 else 0
    t = str(x or "").lower()
    return 1 if t.startswith(("long", "alc", "sub", "buy", "arr")) else -1 if t.startswith(("short", "baj", "sell", "aba")) else 0


def _cambio_en_contra(cambio, side: int, now_ms: int) -> dict | None:
    """Marca de "posible cambio" más reciente (<= CAMBIO_RECIENTE_MIN) en contra de la posición. Acepta dict o lista de dicts con
    t (ms) y dir/lado/direccion; sin t se considera reciente. No es una señal validada: solo se menciona."""
    marcas = cambio if isinstance(cambio, list) else ((cambio.get("marcas") or [cambio]) if isinstance(cambio, dict) else [])
    best = None
    for m in marcas:
        if not isinstance(m, dict):
            continue
        d = _lado_de(m.get("dir", m.get("lado", m.get("direccion"))))
        t = m.get("t")
        edad = (now_ms - int(t)) / 60_000 if (t and now_ms) else None
        if d == -side and (edad is None or 0 <= edad <= CAMBIO_RECIENTE_MIN) and (best is None or (edad or 0) < (best[0] or 0)):
            best = (edad, m)
    if not best:
        return None
    return {"hace_min": round(best[0]) if best[0] is not None else None, "texto": best[1].get("texto") or best[1].get("motivo")}


def guia_posicion(pos: dict, px: float, zonas: list[dict], s15: float, imp: dict | None, cambio=None, now_ms: int = 0) -> dict:
    """Guía técnica (1m/5m) para la posición ABIERTA del usuario: mantener / mover stop / tomar ganancia / salir ya.
    pos: {"side": +1|-1 (o LONG/SHORT), "entrada": precio, "stop": precio o None}. s15: sigma15 en precio. Sin montos en $.
    Salir ya: la guarda de impulso está en contra del lado, o se rompió el piso (LONG) / techo (SHORT) estando en pérdida.
    Stop: detrás de la zona micro 1m más cercana a favor (+ colchón SCALP_COLCHON_SIG σ15), solo si lo ajusta y queda a >= STOP_MIN σ15.
    Ganancia: zona micro más cercana por delante dentro del rango de 15 min (<= SCALP_TP_MAX_SIG σ15); si no, el borde de ese rango.
    No predice dirección: limita el riesgo con niveles del momento."""
    s = _lado_de(pos.get("side"))
    E = float(pos.get("entrada") or px)
    S = float(pos["stop"]) if pos.get("stop") else None
    nombre = "LONG" if s > 0 else "SHORT"
    mot = guarda(imp, s)
    roto = (imp or {}).get("roto_abajo" if s > 0 else "roto_arriba")
    if roto and s * (px - E) < 0 and not any("rompió" in m for m in mot):
        mot.append(f"{'perdió el piso' if s > 0 else 'superó el techo'} {roto:,.0f} y vas en pérdida")
    z1 = [z for z in zonas if z.get("tf") == "1m"] or zonas
    fav = [z for z in z1 if (z["hasta"] < px if s > 0 else z["desde"] > px)]
    zf = max(fav, key=lambda z: z["hasta"], default=None) if s > 0 else min(fav, key=lambda z: z["desde"], default=None)
    stop_nuevo = None
    if zf:
        cand = (zf["desde"] - SCALP_COLCHON_SIG * s15) if s > 0 else (zf["hasta"] + SCALP_COLCHON_SIG * s15)
        if s * (px - cand) >= SCALP_STOP_MIN_SIG * s15 and (S is None or s * (cand - S) > 0):
            stop_nuevo = round(cand, 1)
    cap = SCALP_TP_MAX_SIG * s15
    near = lambda z: s * ((z["desde"] if s > 0 else z["hasta"]) - px)          # noqa: E731
    ahead = sorted((z for z in zonas if near(z) >= SCALP_TP_MIN_SIG * s15), key=near)
    if ahead and near(ahead[0]) <= cap:
        tp, tp_why = round(px + s * near(ahead[0]), 1), f"antes de {_ref(ahead[0])}"
    else:
        tp, tp_why = round(px + s * cap, 1), "lo que suele moverse en 15 min"
    if mot:
        accion = "salir"
    elif stop_nuevo is not None:
        accion = "poner_stop" if S is None else "mover_stop"
    else:
        accion = "mantener"
    cam = _cambio_en_contra(cambio, s, now_ms)
    pnl = s * (px / E - 1) * 100
    partes = [f"Tienes {nombre} desde {E:,.0f} ({'+' if pnl >= 0 else ''}{pnl:.2f} %)."]
    if accion == "salir":
        fr = ", ".join(mot)
        partes.append(f"SAL YA: {fr[0].lower()}{fr[1:]}.")
    else:
        if accion == "mantener":
            partes.append("Mantén." + (f" Tu stop en {S:,.0f} sigue bien." if S else " Pon un stop."))
        else:
            partes.append(f"{'Pon' if accion == 'poner_stop' else 'Mueve'} el stop a {stop_nuevo:,.0f} (detrás de {_ref(zf)}).")
        partes.append(f"Toma ganancia en {tp:,.0f} ({tp_why}).")
    if cam:
        partes.append("Ojo: hay una marca de posible cambio en contra" + (f" de hace {cam['hace_min']} min" if cam["hace_min"] is not None else "") + ".")
    return {"lado": nombre, "side": s, "entrada": round(E, 1), "stop_actual": S, "accion": accion, "motivos": mot,
            "stop_nuevo": stop_nuevo, "stop_zona": _ref(zf) if zf else None, "tomar_ganancia": tp, "tp_motivo": tp_why,
            "pnl_pct": round(pnl, 3), "cambio_en_contra": cam, "frase": " ".join(partes)}


def analizar(px: float, direction: dict | None, flujo: dict | None, micro: dict | None, atr5: float | None, costo_bps: float,
             extras_up: list[tuple[float, str]] | None = None, extras_dn: list[tuple[float, str]] | None = None,
             size_fn=None, prob_fn=None, now_ms: int = 0, pesos: tuple[float, float] | None = None, sigma_fn=None,
             velas: dict | None = None, modo_plan: str | None = None, posicion: dict | None = None, cambio=None) -> dict:
    """posicion: {"side", "entrada", "stop"} de la posición ABIERTA del usuario -> modo "posicion": solo guía para ESA posición
    (`guia_posicion`: mantener / mover stop / tomar ganancia / salir ya), sin plan nuevo. cambio: snapshot["cambio"] (marcas de
    posible cambio); si hay una reciente en contra de la posición, se menciona.
    modo_plan: "scalp" (por defecto MODO_PLAN; objetivo en el rango de 15 min, stop tras la zona micro + colchón, vida 30 min,
    NO ENTRES si R:R neto < 1) o "hora" (plan previo: stop 1-3 ATR 5m, caduca a 4 h).
    extras_up/dn: niveles (precio, etiqueta) arriba/abajo del precio (nivel clave, cuantil 50 % del rango 1h...) para el obj. 2.
    size_fn(entry, stop, tp1, tp2) -> dict (engine.auto_size). prob_fn(tp1, stop) -> {"p_obj1", "p_stop"} calibradas o None.
    sigma_fn(horizonte_min) -> sigma log de primer_paso.sigma_horizonte (sin factor conformal) o None; alimenta `prob_tp1`.
    velas: velas 1m CERRADAS {t,o,h,l,c} (>= 100; ~1500 ideal) para la guarda de impulso: si el lado del puntaje va contra un
    movimiento fuerte o tras romperse su soporte/resistencia, NO se da entrada y el plan pasa a condicional (ver `guarda`)."""
    if not px or px != px:
        return {"disponible": False, "motivo": "Aún no hay precio."}
    zonas = _zonas(micro)
    atr_fb = not (atr5 and atr5 == atr5 and atr5 > 0)
    atr = float(atr5) if not atr_fb else px * 0.001            # sin velas suficientes: 0.10 % del precio, avisado
    sc = puntaje(direction, flujo, pesos)
    scalp = (modo_plan or MODO_PLAN) == "scalp"
    inclin = abs(sc) >= UMBRAL_INCL
    d = (1 if sc > 0 else -1) if inclin else 0
    up = [(p, w) for p, w in (extras_up or []) if p and p > px]
    dn = [(p, w) for p, w in (extras_dn or []) if p and p < px]
    out = {"disponible": True, "t": int(now_ms), "price": round(px, 1), "puntaje": round(sc, 3), "atr5_pct": round(atr / px * 100, 3),
           "n_zonas": len(zonas), "componentes": dict(zip(("sesgo", "flujo"), componentes(direction, flujo))),
           "pesos": list(pesos or (W_SESGO, W_FLUJO)), "aviso": AVISO, "advertencias": []}
    if atr_fb:
        out["advertencias"].append("Sin velas suficientes para el ATR 5m: se usa 0.10 % del precio como ruido.")
    if not zonas:
        out["advertencias"].append("Sin zonas micro 1m/5m: stop y objetivos salen de ATR, no de niveles.")
    escs: list[dict] = []
    imp, bloq, sg = None, [], None
    if sigma_fn:
        try:
            sg = sigma_fn(horizonte_plan())
        except Exception:  # noqa: BLE001 — accesorio
            sg = None
    if velas is not None:
        todos = [p for p, _ in (extras_up or []) + (extras_dn or []) if p]
        imp = impulso(velas, px, sg if horizonte_plan() == 60 else None,
                      [z["desde"] for z in zonas] + todos, [z["hasta"] for z in zonas] + todos)
        out["impulso"] = imp
    if scalp:
        s15, s15_f = sigma15(px, sigma_fn, velas, atr)
        out.update(modo_plan="scalp", vida_min=SCALP_VIDA_MIN, sigma15_pct=round(s15 * 100, 4), sigma15_fuente=s15_f,
                   historial_scalp=HISTORIAL_SCALP)
        mk = lambda d_, ent_, ref_, ex_, tp_: lado_scalp(d_, ent_, zonas, ent_ * s15, costo_bps, ref=ref_, extras=ex_, tipo=tp_)  # noqa: E731
    else:
        out.update(modo_plan="hora", vida_min=CADUCA_MIN)
        mk = lambda d_, ent_, ref_, ex_, tp_: lado(d_, ent_, zonas, atr, costo_bps, ref=ref_, extras=ex_, tipo=tp_)  # noqa: E731
    if posicion and _lado_de(posicion.get("side")):
        s15p = sigma15(px, sigma_fn, velas, atr)[0] * px
        g = guia_posicion(posicion, px, zonas, s15p, imp, cambio, now_ms)
        tit = {"salir": "SAL YA", "mover_stop": "Mueve el stop", "poner_stop": "Pon stop", "mantener": "Mantén"}[g["accion"]]
        out.update(modo="posicion", modo_plan="posicion", modo_titulo=f"Guía para tu {g['lado']} abierto", dir=g["side"],
                   dir_name=g["lado"], guia=g, escenarios=[], frase=g["frase"], titular=f"{tit} ({g['lado']} abierto)",
                   estado="posicion", vigente=True, fuertes=_fuertes(zonas, px, up, dn), vale=None)
        return out
    out["modo_titulo"] = "Plan nuevo (no tienes posición): LONG, SHORT o esperar"
    if d:
        entry, tipo, zref = _entrada(d, px, zonas, atr)
        if not (IMP_SOLO_MERCADO and tipo != "mercado"):
            bloq = guarda(imp, d)
    if bloq:
        fr = ", ".join(bloq) + (": no compres todavía." if d > 0 else ": no vendas todavía.")
        out["guarda"] = {"activa": True, "lado_bloqueado": "LONG" if d > 0 else "SHORT", "motivos": bloq, "frase": fr[0].upper() + fr[1:]}
    if d and not bloq:
        e = mk(d, entry, zref, up if d > 0 else dn, tipo)
        e["condicion"] = None
        if zref:                                    # nivel que justifica el lado: un cierre 5m más allá invalida el plan (seguir)
            e["soporte"] = zref["desde"] if d > 0 else zref["hasta"]
        escs.append(e)
        out.update(modo="direccional", dir=d, dir_name=e["dir_name"], fuerza=fuerza_de(sc))
        raz = list((direction or {}).get("reasons") or [])[:1]
        raz += [r["texto"] for r in (flujo or {}).get("razones", []) if r.get("lado") == d][:1]
        raz.append(("Entrada límite en " if tipo == "límite" else "Entrada a mercado; ") + (_ref(zref) if zref else "sin zona micro cercana a favor"))
        out["razones"] = [r for r in raz if r][:3]
        out["titular"] = f"{e['dir_name']} {'a mercado' if tipo == 'mercado' else 'con límite'} ({out['fuerza']})"
    else:
        res = [z for z in zonas if z["desde"] > px]
        sup = [z for z in zonas if z["hasta"] < px]
        zr = min(res, key=lambda z: z["desde"], default=None)
        zs = max(sup, key=lambda z: z["hasta"], default=None)
        X = zr["hasta"] if zr else px + 0.5 * atr
        W = zs["desde"] if zs else px - 0.5 * atr
        if bloq and d > 0 and imp and imp.get("roto_abajo") and imp["roto_abajo"] > px:
            X = imp["roto_abajo"]                                   # comprar solo si recupera el piso perdido
            zr = next((z for z in zonas if z["desde"] <= X <= z["hasta"]), None)
        if bloq and d < 0 and imp and imp.get("roto_arriba") and imp["roto_arriba"] < px:
            W = imp["roto_arriba"]                                  # vender solo si vuelve a perder el techo superado
            zs = next((z for z in zonas if z["desde"] <= W <= z["hasta"]), None)
        el = mk(1, X, zr, up, "si rompe")
        es = mk(-1, W, zs, dn, "si rompe")
        el["condicion"] = f"LONG si rompe y cierra 5m arriba de {X:,.0f}"
        es["condicion"] = f"SHORT si pierde {W:,.0f} y cierra 5m abajo"
        el["trigger"], es["trigger"] = round(X, 1), round(W, 1)
        escs += [el, es]
        out.update(modo="condicional", dir=0, dir_name="CONDICIONAL", fuerza="sin inclinación")
        out["razones"] = [(f"El puntaje apuntaba a {'LONG' if d > 0 else 'SHORT'}, pero {out['guarda']['frase'][0].lower()}"
                           f"{out['guarda']['frase'][1:]} Se esperan niveles." if bloq else
                           "Sin inclinación clara (puntaje ≈ 0): se esperan niveles, no se adivina el lado."),
                          (f"Resistencia: {_ref(zr)}" if zr else "Sin resistencia micro: nivel a 0.5×ATR 5m"),
                          (f"Soporte: {_ref(zs)}" if zs else "Sin soporte micro: nivel a 0.5×ATR 5m")]
        out["titular"] = f"{el['condicion']} (stop {el['stop']:,.0f}, obj {el['tp1']:,.0f}) · {es['condicion']} (stop {es['stop']:,.0f}, obj {es['tp1']:,.0f})"
    out["escenarios"] = escs
    prin = escs[0]
    if size_fn:
        for e in escs:
            try:
                e["tamano"] = size_fn(e["entry"], e["stop"], e["tp1"], e["tp2"])
            except Exception:  # noqa: BLE001 — el tamaño es accesorio
                e["tamano"] = None
        out["tamano"] = prin.get("tamano")
    if prob_fn:
        try:
            for e in escs:
                p = prob_fn(e["tp1"], e["stop"])
                e["prob"] = p
            out["prob"] = prin.get("prob")
        except Exception:  # noqa: BLE001
            out["prob"] = None
    if sigma_fn:
        try:
            sg15 = sigma_fn(15)                    # scalping 1m/5m: primero el horizonte de 15 min; si no hay calibración, 60 min
        except Exception:  # noqa: BLE001
            sg15 = None
        for e in escs:
            e["sigma_t"] = int(now_ms or 0)
            p0 = e["entry"] if e["tipo"] != "mercado" else px
            r = prob_tp1(e, p0, sg15, 15, now_ms) if sg15 else None
            e["sigma_h"] = round(sg15, 6) if r else (round(sg, 6) if sg else None)
            e["prob_tp1"] = r or prob_tp1(e, p0, sg, horizonte_plan(), now_ms)
            if e["prob_tp1"] and e["tipo"] != "mercado":
                e["prob_tp1"]["si_se_llena"] = True          # límite: prob. desde la entrada, condicionada a que se llene (auditoría)
        out["prob_tp1"] = prin.get("prob_tp1")
    for e in escs:
        if e["rr1"] < 1.0:
            out["advertencias"].append(f"{e['dir_name']}: R:R neto {e['rr1']:.2f} (<1): los costos ({e['costo_pct']:.2f} % ida y vuelta) pesan mucho frente al recorrido.")
    for e in escs:
        e["vale"] = vale_de(e["rr1"])
        if scalp and e["rr1"] < SCALP_RR_MIN:
            e["vale"] = "no"
    out["vale"] = prin["vale"] if out["modo"] == "direccional" else max((e["vale"] for e in escs), key=("no", "justo", "sí").index)
    if scalp:
        out["no_entres"] = all(e["rr1"] < SCALP_RR_MIN for e in escs) if out["modo"] == "condicional" else prin["rr1"] < SCALP_RR_MIN
    out["inclinacion"] = out["fuerza"] if out["modo"] == "direccional" else "sin inclinación"
    if bloq:
        out["fuerza"] = out["inclinacion"] = "en pausa (impulso en contra)"
        out["titular"] = f"Espera ({out['guarda']['lado_bloqueado']} en pausa por impulso en contra) · " + out["titular"]
    out["frase"] = _frase(out)
    if scalp and out["no_entres"]:
        e = max(escs, key=lambda x: x["rr1"])
        out["titular"] = "NO ENTRES · " + out["titular"]
        pre = (out.get("guarda") or {}).get("frase") or ""
        base = out["frase"][len(pre):].strip() if pre and out["frase"].startswith(pre) else out["frase"]
        out["frase"] = (f"{pre + ' ' if pre else ''}NO ENTRES: en 15 min lo normal es moverse ~{out['sigma15_pct']:.2f} %; el objetivo realista "
                        f"(${e['tp1']:,.0f}) no paga comisiones ({e['costo_pct']:.2f} % ida y vuelta) con al menos 1 a 1 "
                        f"(R:R neto {e['rr1']:.2f}). Vuelve a analizar en unos minutos. Referencia: {base}")
    elif scalp:
        out["frase"] += f" Plan de {SCALP_VIDA_MIN} min: si en ese tiempo no toca objetivo ni stop, sal y vuelve a analizar."
    out["fuertes"] = _fuertes(zonas, px, up, dn)
    out["estado"] = "esperando" if out["modo"] == "condicional" or prin["tipo"] == "límite" else "abierto"
    for e in escs:
        e["estado"] = "esperando" if (out["modo"] == "condicional" or e["tipo"] == "límite") else "abierto"
    return out


def horizonte_plan() -> int:
    """Horizonte calibrado (15, 60 o 240 min) más cercano a la vida típica del plan (VIDA_PLAN_MIN)."""
    return min(HORIZ_CALIBRADOS, key=lambda h: abs(h - VIDA_PLAN_MIN))


def prob_tp1(e: dict, px: float, sigma: float | None, horizonte_min: int, now_ms: int = 0, simbolo: str = "BTCUSDT") -> dict | None:
    """P(tocar obj. 1 antes que el stop) calibrada (primer_paso) desde `px`. None si falta sigma/calibración (no se muestra).
    NO es una predicción de dirección. Hora UTC: la de now_ms (o la actual)."""
    if not sigma or not e.get("tp1") or not e.get("stop"):
        return None
    from . import primer_paso as pp
    hora = int(now_ms // 3_600_000 % 24) if now_ms else time.gmtime().tm_hour
    try:
        r = pp.prob_tp_antes_stop(px, e["tp1"], e["stop"], "long" if e["dir"] > 0 else "short", sigma, horizonte_min,
                                  simbolo=simbolo, hora_utc=hora)
    except Exception:  # noqa: BLE001
        return None
    if r.get("prob") is None:
        return None
    return {"prob": r["prob"], "horizonte_min": horizonte_min, "n_hist": r["n_hist"],
            "calibracion_error_pp": r["calibracion_error_pp"], "fuente": r["fuente"], "aprox": bool(r.get("aprox"))}


def desde_aqui(e: dict, px: float, now_ms: int = 0) -> dict:
    """Con el precio ACTUAL: % que ganarías en obj. 1 / obj. 2, % que perderías en el stop y R:R neto restante a obj. 1.
    No sustituye a `rr1`/`vale` (congelados al crear el plan)."""
    d = e["dir"]
    cost = px * float(e.get("costo_pct") or 0) / 100
    gana1, gana2, pierde = d * (e["tp1"] - px), d * (e["tp2"] - px), d * (px - e["stop"])
    rr = round((gana1 - cost) / (max(pierde, 0.0) + cost), 2) if (max(pierde, 0.0) + cost) > 0 else None
    hz = (e.get("prob_tp1") or {}).get("horizonte_min") or horizonte_plan()
    vieja = bool(now_ms and e.get("sigma_t") and now_ms - e["sigma_t"] > hz * 60_000)   # sigma congelada ya caducó: no se muestra
    return {"prob_tp1": None if vieja else prob_tp1(e, px, e.get("sigma_h"), hz, now_ms),
            "precio": round(px, 1), "gana_tp1_pct": round(gana1 / px * 100, 3), "gana_tp2_pct": round(gana2 / px * 100, 3),
            "pierde_stop_pct": round(max(pierde, 0.0) / px * 100, 3), "rr1_actual": rr,
            "vale_actual": vale_de(rr) if rr is not None and gana1 > 0 else "no"}


CADUCA_MIN = 240           # = feedback.EXPIRA_MS: sin activarse (o abierto sin resolver) en 4 h el plan caduca
AVISO_FIN = {"stop": "Tocó el stop: este plan terminó.",
             "invalidado": "Se rompió el nivel que justificaba el plan (cierre 5m del otro lado): ya no vale; si estás dentro, sal.",
             "caducado": "El plan caducó (sin resolverse en su vida útil): si estás dentro, sal a mercado.",
             "obj2": "Llegó al objetivo 2: plan terminado.", "obj1": "Tocó el objetivo 1 y luego volvió: plan terminado."}


def seguir(plan: dict | None, px: float, close5: float | None = None, now_ms: int = 0) -> dict | None:
    """Actualiza `estado` de cada escenario con el precio en vivo: esperando -> abierto -> obj1 -> obj2 | stop | invalidado | caducado.
    Condicional: se dispara cuando un cierre 5m (posterior al análisis; close5, None si no hay) cruza el nivel; el lado contrario queda cancelado.
    Direccional: un cierre 5m posterior más allá del nivel que lo justificaba (`soporte`: borde lejano de su zona) lo INVALIDA de inmediato.
    Sin activarse en CADUCA_MIN (o abierto sin resolver en CADUCA_MIN) -> caducado. `vigente`=False + `aviso_estado` piden re-analizar.
    Plan fijo: no se recalcula, solo se anota cuál nivel tocó el precio (y cuándo)."""
    if not plan or not plan.get("disponible") or not px or px != px or plan.get("modo") == "posicion":
        return plan
    escs = plan["escenarios"]
    vida = int(plan.get("vida_min") or CADUCA_MIN)              # scalping: 30 min; plan "hora": 240 min
    for e in escs:
        if e.get("final"):
            continue
        d, st = e["dir"], e["estado"]
        if st == "cancelado":
            continue
        t_ref = (e.get("t_abierto") or plan.get("t")) if st != "esperando" else plan.get("t")   # a mercado: abierto desde el análisis
        if now_ms and t_ref and st in ("esperando", "abierto") and now_ms - t_ref > vida * 60_000:
            e["estado"], e["final"], e["t_final"] = "caducado", True, now_ms
            continue
        if st == "esperando":
            trig = e.get("trigger")
            if trig is not None:                                   # condicional: cierre 5m más allá del nivel
                if close5 is not None and d * (close5 - trig) > 0:      # solo cuenta un cierre 5m POSTERIOR al análisis (lo valida el motor)
                    e["estado"], e["t_abierto"] = "abierto", now_ms
                    for o in escs:
                        if o is not e and o["estado"] == "esperando":
                            o["estado"] = "cancelado"
            elif d * (px - e["entry"]) <= 0:                       # límite alcanzado
                e["estado"], e["t_abierto"] = "abierto", now_ms
            if e["estado"] == "esperando":
                continue
            st = "abierto"
        if st in ("abierto", "obj1"):
            sop = e.get("soporte")
            if d * (px - e["stop"]) <= 0:
                if st == "obj1":
                    e["final"], e["t_final"] = True, now_ms          # ya había tocado obj. 1: cierre posterior, se conserva obj1
                else:
                    e["estado"], e["final"], e["t_final"] = "stop", True, now_ms
            elif d * (px - e["tp2"]) >= 0:
                e["estado"], e["final"], e["t_final"] = "obj2", True, now_ms
            elif st == "abierto" and d * (px - e["tp1"]) >= 0:
                e["estado"], e["t_obj1"] = "obj1", now_ms
            elif st == "abierto" and sop is not None and close5 is not None and d * (close5 - sop) < 0:
                e["estado"], e["final"], e["t_final"] = "invalidado", True, now_ms      # perdió el soporte (LONG) / resistencia (SHORT)
    for e in escs:
        if e["estado"] != "cancelado":
            e["desde_aqui"] = desde_aqui(e, px, now_ms)
    plan["vale_congelado"] = True
    act = [e for e in escs if e["estado"] != "cancelado"]
    fin = [e for e in act if e["estado"] in ("stop", "obj1", "obj2", "invalidado")]
    cad = [e for e in act if e["estado"] == "caducado"]
    plan["estado"] = (fin[0]["estado"] if fin else next((e["estado"] for e in act if e["estado"] == "abierto"),
                                                        "caducado" if cad and len(cad) == len(act) else "esperando"))
    plan["resultado"] = ({"estado": fin[0]["estado"], "dir_name": fin[0]["dir_name"], "t": fin[0].get("t_final") or fin[0].get("t_obj1")}
                         if fin else None)
    plan["vigente"] = bool(act) and not all(e.get("final") for e in act)
    est = next((e["estado"] for e in act if e.get("final")), plan["estado"])
    plan["aviso_estado"] = None if plan["vigente"] else (AVISO_FIN.get(est, "Plan terminado.") + " La app decide sola si conviene otro (cada cierre de 5 min).")
    return plan
