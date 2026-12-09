"""Setup de trading estilo analista (entrada, stop, objetivos) a partir de niveles REALES; SIN probabilidades.

- Escenario "principal": dirección de DirectionBias (LONG/SHORT). Si es SIN VENTAJA: dos escenarios condicionales
  ("si rompe y cierra 1h arriba de X => LONG", "si pierde W => SHORT") con X/W = máximo/mínimo de estructura reciente 1h-4h.
- Stop: detrás de la ZONA de demanda/oferta vigente más cercana (+0.15 x ATR 1h, mín 0.3 %); si la zona está a > 1.5 %, entrada
  límite en su borde ("esperar retroceso"). Sin zonas: detrás del swing/máx-mín (+0.25 x ATR 1h); distancia 0.3-3 %.
- En SIN VENTAJA, un setup técnico con zona cercana pasa a ser el principal (marcado sin confirmación de tendencia).
- Objetivos: siguientes niveles (estructura, key_levels, imanes de liquidación ESTIMADOS); tp1 >= max(4 x costos ida y vuelta,
  0.6 x ATR 1h) (adaptativo a la volatilidad, sin mínimo fijo en %), R:R >= 1.5 (se prefiere >= 2), tp2 <= 5 %.
  Si no hay recorrido suficiente => "no operar" (no se dibuja como entrada).
- Evaluación: cada escenario guardado se marca al tocar tp1/tp2/stop (o expira a 72 h). Pesimista: si en una misma vela
  se toca stop y objetivo, cuenta el stop. No es un pronóstico validado.
"""
from __future__ import annotations

import numpy as np

from . import indicators as ind
from . import structure as stc
from .bias import H_MS, _closed, htf_aligned

EXPIRA_MS = 72 * H_MS
STOP_MIN, STOP_MAX = 0.003, 0.03
ZONA_MAX = 0.03                    # zona a más de 3 % del precio: demasiado lejos para esperar el retroceso
ZONA_LEJOS = 0.015                 # zona más lejos que esto => esperar retroceso con entrada límite en su borde
MARGEN_ZONA = 0.15                 # x ATR(1h) detrás de la zona
TP_MAX, RR_MIN = 0.05, 1.5
COSTO_X, ATR_TP_MIN = 4.0, 0.6      # objetivo mínimo adaptativo = max(4 x costos ida y vuelta, 0.6 x ATR 1h)
FEE_BPS, SLIP_BPS = 4.0, 1.0
RR_PREF = 2.0
ATR_MARGEN = 0.25
FUERZA_TP = 0.3
AVISO = "Predicción no validada, no es asesoría financiera."
_TF_W = {"1h": 0.4, "4h": 0.6, "1d": 0.8}
NOMBRES = {"principal": "Principal", "long_si_rompe": "Si rompe arriba", "short_si_pierde": "Si pierde abajo"}


def _f(p: float) -> str:
    return f"{p:,.0f}"


def _pct(x: float) -> str:
    return f"{x:+.2f} %".replace("-", "−")


def es_label(lbl: str) -> str:
    """Etiqueta de key_levels en español natural: 'Máx día ant' -> 'máximo de ayer'."""
    if lbl.startswith("Redondo"):
        try:
            return "número redondo " + _f(float(lbl.split()[-1]))
        except ValueError:
            return lbl.lower()
    s = lbl
    for a, b in (("Máx ", "máximo "), ("Mín ", "mínimo "), ("Apertura ", "apertura ")):
        if s.startswith(a):
            s = b + s[len(a):]
    for a, b in ((" día ant", " de ayer"), (" día", " de hoy"), (" semana", " de la semana"), (" sem", " semanal"),
                 (" mes", " del mes"), (" 7d", " de 7 días")):
        s = s.replace(a, b)
    return s


# ----------------------------------------------------------------------------- niveles
def structure_levels(c1: dict) -> list[dict]:
    """Swings confirmados (1h/4h/1d) y zonas vigentes como niveles: {price, label, strength, src, side}.
    side 'L' (soporte: mínimo/demanda) o 'H' (resistencia: máximo/oferta)."""
    out: list[dict] = []
    tfs = {"1h": (c1, 3)}
    for tf, k, n in (("4h", 4, 3), ("1d", 24, 2)):
        try:
            ag, _ = htf_aligned(c1, k)
        except Exception:  # noqa: BLE001
            continue
        if len(ag.get("c", ())) >= 2 * n + 4:
            tfs[tf] = (ag, n)
    for tf, (a, n) in tfs.items():
        if len(a["c"]) < 2 * n + 4:
            continue
        sc = stc.scan(a, n)
        for sw in sc["swings"][-10:]:
            hi = sw["tipo"] == "H"
            out.append({"price": sw["precio"], "label": f"{'máximo' if hi else 'mínimo'} de {tf}", "strength": _TF_W[tf],
                        "src": "swing", "side": "H" if hi else "L", "tf": tf})
        for z in [z for z in sc["zones"] if not z["mitigada"]][-3:]:
            dem = z["dir"] == 1
            out.append({"price": z["lo"] if dem else z["hi"], "label": f"zona de {'demanda' if dem else 'oferta'} {tf}",
                        "strength": _TF_W[tf], "src": "zone", "side": "L" if dem else "H", "tf": tf,
                        "lo": z["lo"], "hi": z["hi"], "t": int(a["t"][z["idx"]])})
    return out


def _all_levels(c1: dict, key_lv: list[dict], magnets: dict | None) -> list[dict]:
    lv = structure_levels(c1)
    for x in key_lv or []:
        if x["kind"] in ("hvn", "lvn", "open", "vwap_band"):   # ruido: no son máximos/mínimos previos relevantes
            continue
        side = "L" if x["kind"] == "low" else "H" if x["kind"] == "high" else None
        lv.append({"price": float(x["price"]), "label": es_label(x["label"]), "strength": float(x["strength"]),
                   "src": "key", "side": side, "kind": x["kind"]})
    for dr in ("up", "down"):
        for m in (magnets or {}).get(dr, []) or []:
            lv.append({"price": float(m["price"]), "label": "zona de liquidaciones ESTIMADA", "strength": 0.5,
                       "src": "liq", "side": None, "estimado": True})
    return lv


# ----------------------------------------------------------------------------- un escenario
def _no_operar(sid: str, d: int, tipo: str, entry: float, trigger: float | None, motivo: str, cond: str | None) -> dict:
    return {"id": sid, "dir": d, "dir_name": "LONG" if d > 0 else "SHORT", "tipo": tipo, "trigger": trigger,
            "condicion": cond, "operable": False, "entry": entry, "stop": None, "tp1": None, "tp2": None, "rr1": None,
            "rr2": None, "stop_dist_pct": None, "tp1_dist_pct": None, "tp2_dist_pct": None, "stop_reason": None,
            "tp_reasons": [], "motivo": motivo}


def _zonas(levels: list[dict], d: int, px: float) -> list[dict]:
    """Zonas 1h/4h vigentes del lado del stop (demanda para LONG, oferta para SHORT), de la más cercana a la más lejana."""
    side = "L" if d > 0 else "H"
    z = [x for x in levels if x["src"] == "zone" and x["side"] == side and x["tf"] in ("1h", "4h")
         and d * (px - (x["hi"] if d > 0 else x["lo"])) > -0.001 * px]
    return sorted(z, key=lambda x: abs(px - (x["hi"] if d > 0 else x["lo"])))


def plan(sid: str, d: int, entry: float, levels: list[dict], atr1h: float, tipo: str = "ahora",
         trigger: float | None = None, cond: str | None = None, zonas: bool = True,
         costo_bps: float = 2 * (FEE_BPS + SLIP_BPS)) -> dict:
    """Entrada/stop/objetivos para `d` (+1 LONG, -1 SHORT) con entrada en `entry`. Con `zonas`, el stop va detrás de la zona
    de demanda/oferta más cercana (o entrada límite en su borde si está lejos); si no hay, detrás del swing/nivel."""
    side = "L" if d > 0 else "H"
    px_now = float(entry)                     # precio actual (antes de una posible entrada límite)
    zone = None
    st = None
    if zonas:
        for z in _zonas(levels, d, entry):
            edge = z["hi"] if d > 0 else z["lo"]
            far = z["lo"] if d > 0 else z["hi"]
            s = far - d * MARGEN_ZONA * atr1h
            if abs(entry / edge - 1) > ZONA_MAX:                   # demasiado lejos: usar estructura cercana
                break
            if abs(entry / edge - 1) > ZONA_LEJOS:                 # lejos: esperar retroceso, entrada límite en el borde
                if tipo == "ahora":
                    entry, tipo, trigger = float(edge), "retroceso", float(edge)
                    cond = f"si el precio retrocede a {_f(edge)} (borde de la zona)"
                else:
                    continue
            dist = d * (entry - s) / entry
            if dist < STOP_MIN:
                s = entry - d * STOP_MIN * entry
                dist = STOP_MIN
            if dist <= STOP_MAX:
                st, zone = (s, z), z
            break
    if st is None:
        entry0 = entry
        margen = ATR_MARGEN * atr1h
        stops = sorted([x for x in levels if x["side"] == side and d * (entry - x["price"]) > 0],
                       key=lambda x: d * (entry - x["price"]))
        for x in stops:                                   # el más cercano que deje al menos 0.3 % de distancia
            s = x["price"] - d * margen
            dist = d * (entry - s) / entry
            if dist < STOP_MIN:
                continue
            if dist <= STOP_MAX:
                st = (s, x)
            break
        entry = entry0
    if st is None:
        return _no_operar(sid, d, tipo, entry, trigger, "no hay un nivel de estructura que sirva de stop entre 0.3 % y 3 % "
                          "del precio: no operar", cond)
    stop, sx = st
    risk = d * (entry - stop)
    tp_min = max(COSTO_X * costo_bps / 1e4 * entry, ATR_TP_MIN * atr1h)     # recorrido mínimo al objetivo 1 (precio)
    # Con entrada límite (retroceso), el objetivo debe estar más allá del precio ACTUAL (p. ej. volver al máximo previo):
    # comprar en el retroceso para vender por debajo de donde ya está el precio no tiene sentido.
    tc = sorted([x for x in levels if tp_min <= d * (x["price"] - entry) <= TP_MAX * entry and x["strength"] >= FUERZA_TP
                 and (tipo != "retroceso" or d * (x["price"] - px_now) > 0)],
                key=lambda x: d * (x["price"] - entry))
    t1 = next((x for x in tc if d * (x["price"] - entry) >= RR_PREF * risk), None) \
        or next((x for x in tc if d * (x["price"] - entry) >= RR_MIN * risk), None)
    if t1 is None:
        return _no_operar(sid, d, tipo, entry, trigger, "no hay recorrido suficiente: no operar", cond)
    t2 = next((x for x in tc if d * (x["price"] - t1["price"]) >= 0.005 * entry and x["strength"] >= 0.5), None) \
        or next((x for x in tc if d * (x["price"] - t1["price"]) >= 0.005 * entry), None)
    rs = lambda x: x["label"] if x["label"].startswith("número redondo") else f"{x['label']} {_f(x['price'])}"  # noqa: E731
    pc = lambda p: round((p / entry - 1) * 100, 2)  # noqa: E731
    return {"id": sid, "dir": d, "dir_name": "LONG" if d > 0 else "SHORT", "tipo": tipo, "trigger": trigger, "condicion": cond,
            "operable": True, "entry": float(entry), "stop": float(stop), "tp1": float(t1["price"]),
            "tp2": float(t2["price"]) if t2 else None, "rr1": round(d * (t1["price"] - entry) / risk, 2),
            "rr2": round(d * (t2["price"] - entry) / risk, 2) if t2 else None,
            "stop_dist_pct": pc(stop), "tp1_dist_pct": pc(t1["price"]), "tp2_dist_pct": pc(t2["price"]) if t2 else None,
            "stop_reason": f"{'bajo' if d > 0 else 'sobre'} {'la' if sx['src'] == 'zone' else 'el'} {sx['label']} {_f(sx['price'])} + margen",
            "zona": ({"lo": zone["lo"], "hi": zone["hi"], "t": zone["t"], "tf": zone["tf"], "dir": 1 if zone["side"] == "L" else -1}
                     if zone else None),
            "tp_reasons": [rs(t1)] + ([rs(t2)] if t2 else []), "tp_estimado": [bool(t1.get("estimado"))] + ([bool(t2.get("estimado"))] if t2 else []),
            "tp1_min_pct": round(tp_min / entry * 100, 3), "motivo": None}


def _triggers(c1: dict, px: float, levels: list[dict]) -> tuple[float, float]:
    """X = resistencia de estructura 1h/4h más cercana por encima; W = soporte más cercano por debajo
    (si no hay swing, máx/mín de las últimas 24 velas de 1h)."""
    hi = [x["price"] for x in levels if x["src"] == "swing" and x["tf"] in ("1h", "4h") and x["side"] == "H" and x["price"] > px * 1.001]
    lo = [x["price"] for x in levels if x["src"] == "swing" and x["tf"] in ("1h", "4h") and x["side"] == "L" and x["price"] < px * 0.999]
    X = min(hi) if hi else max(float(c1["h"][-24:].max()), px * 1.001)
    W = max(lo) if lo else min(float(c1["l"][-24:].min()), px * 0.999)
    return float(X), float(W)


def _texto(esc: list[dict], dir_name: str) -> list[str]:
    def sal(e):
        return (f"Si sale mal: {'si baja de' if e['dir'] > 0 else 'si sube de'} {_f(e['stop'])} ({_pct(e['stop_dist_pct'])}), "
                f"{e['stop_reason']}, sal de la operación.")

    def obj(e):
        s = f"Objetivo 1: {_f(e['tp1'])} ({_pct(e['tp1_dist_pct'])}) en {e['tp_reasons'][0]}."
        if e["tp2"]:
            s += f" Objetivo 2: {_f(e['tp2'])} ({_pct(e['tp2_dist_pct'])}) en {e['tp_reasons'][1]}."
        return s + f" Relación riesgo/beneficio {e['rr1']:.1f} a 1."
    out: list[str] = []
    if dir_name == "SIN VENTAJA":
        out.append("Ahora no hay ventaja clara de tendencia: lo mejor es esperar a que el precio defina hacia dónde va.")
        for e in esc:
            if e["id"] == "principal":
                out.append(f"Setup técnico (sin confirmación de tendencia): {e['dir_name']} "
                           f"{'ahora' if e['tipo'] == 'ahora' else 'si retrocede a ' + _f(e['entry'])}. "
                           f"Entrada {_f(e['entry'])}. {obj(e)} {sal(e)}")
                continue
            lado = "arriba" if e["dir"] > 0 else "abajo"
            if not e["operable"]:
                out.append(f"Si rompe {lado} de {_f(e['trigger'])}: {e['motivo']}.")
                continue
            out.append(f"Si rompe {lado} de {_f(e['trigger'])} y cierra una vela de 1h {'por encima' if e['dir'] > 0 else 'por debajo'}: "
                       f"{e['dir_name']}. Entrada {_f(e['entry'])}. {obj(e)} {sal(e)}")
    else:
        e = esc[0]
        if not e["operable"]:
            out.append(f"El sesgo es {dir_name}, pero {e['motivo']}.")
        else:
            out.append(f"Qué esperar: el sesgo es {dir_name} ({'alcista' if e['dir'] > 0 else 'bajista'}); se busca que el precio "
                       f"{'suba' if e['dir'] > 0 else 'baje'} hacia {_f(e['tp1'])}.")
            out.append(f"Dónde entrar: {'ahora, cerca de' if e['tipo'] == 'ahora' else 'espera el retroceso a'} {_f(e['entry'])}"
                       f"{'' if e['tipo'] == 'ahora' else ' (borde de la zona; no entres antes)'}.")
            out.append(sal(e))
            out.append(obj(e))
    if any(e.get("tp_estimado") and any(e["tp_estimado"]) for e in esc if e["operable"]):
        out.append("Las zonas de liquidaciones son una ESTIMACIÓN, no posiciones reales.")
    out.append(AVISO)
    return out


def build_setup(direction: dict, series: dict, price: float, now_ms: int, key_lv: list[dict] | None = None,
                magnets: dict | None = None, fee_bps: float = FEE_BPS, slip_bps: float = SLIP_BPS) -> dict:
    """series: {"1h": arrays} (se usan solo velas cerradas). direction: salida de DirectionBias.update."""
    c1 = _closed(series["1h"], H_MS, now_ms)
    if len(c1["c"]) < 60:
        return {"disponible": False, "motivo": "Sin velas de 1h suficientes"}
    atr = float(ind.atr(c1["h"], c1["l"], c1["c"], 14)[-1])
    if not atr == atr or atr <= 0:
        return {"disponible": False, "motivo": "ATR no disponible"}
    px = float(price)
    lv = _all_levels(c1, key_lv or [], magnets)
    dn = direction.get("dir") or "SIN VENTAJA"
    d = direction.get("dir_code")
    if d is None:
        d = {"LONG": 1, "SHORT": -1}.get(dn, 0)
    cb = 2 * (fee_bps + slip_bps)
    esc: list[dict] = []
    if d:
        esc.append(plan("principal", int(d), px, lv, atr, costo_bps=cb))
    else:
        tec = [e for e in (plan("principal", 1, px, lv, atr, costo_bps=cb), plan("principal", -1, px, lv, atr, costo_bps=cb)) if e["operable"] and e["zona"]]
        if tec:                                        # setup técnico con zona cercana: principal aunque no haya tendencia
            e = max(tec, key=lambda e: e["rr1"])
            e["tecnico"] = True
            e["nota"] = "setup técnico (sin confirmación de tendencia)"
            esc.append(e)
        X, W = _triggers(c1, px, lv)
        esc.append(plan("long_si_rompe", 1, X, lv, atr, "si rompe", X, f"si rompe y cierra 1h por encima de {_f(X)}", costo_bps=cb))
        esc.append(plan("short_si_pierde", -1, W, lv, atr, "si rompe", W, f"si pierde {_f(W)}", costo_bps=cb))
    return {"disponible": True, "t": int(now_ms), "price": px, "dir": dn, "dir_code": int(d), "sin_ventaja": not d,
            "atr1h": round(atr, 2), "escenarios": esc, "principal": "principal" if esc[0]["id"] == "principal" else None, "expira_h": 72,
            "texto": _texto(esc, dn), "aviso": AVISO}


# ----------------------------------------------------------------------------- evaluación
def evaluate_row(r: dict, a: dict, now_ms: int) -> dict:
    """r: {t, dir, tipo, trigger, entry, stop, tp1, tp2}; a: arrays de velas (t apertura ms, h, l) de la temporalidad
    más fina disponible. Devuelve {status: pendiente|abierta|cerrada, result: None|tp1|tp2|stop|expira|sin_entrada,
    entry_t, tp1_t, result_t}."""
    d, t0 = int(r["dir"]), int(r["t"])
    end = t0 + EXPIRA_MS
    T, H, L = np.asarray(a["t"], float), np.asarray(a["h"], float), np.asarray(a["l"], float)
    ahora = r["tipo"] == "ahora"
    limite = r["tipo"] == "retroceso"
    entered, entry_t = ahora, (t0 if ahora else None)
    tp1_t = res = res_t = None
    stop, tp1, tp2, trig = r["stop"], r["tp1"], r.get("tp2"), r.get("trigger")
    for i in np.flatnonzero((T >= t0) & (T <= end)):
        t, h, lw = int(T[i]), H[i], L[i]
        hs = (lw <= stop) if d > 0 else (h >= stop)
        if not entered:
            hit = ((lw <= trig) if d > 0 else (h >= trig)) if limite else ((h >= trig) if d > 0 else (lw <= trig))
            if hit:
                entered, entry_t = True, t
                if hs:
                    res, res_t = "stop", t
                    break
            continue
        h1 = (h >= tp1) if d > 0 else (lw <= tp1)
        h2 = tp2 is not None and ((h >= tp2) if d > 0 else (lw <= tp2))
        if tp1_t is None:
            if hs:
                res, res_t = "stop", t
                break
            if h1:
                tp1_t = t
                if h2:
                    res, res_t = "tp2", t
                    break
        else:
            if hs:
                res, res_t = "tp1", t
                break
            if h2:
                res, res_t = "tp2", t
                break
    out = {"entry_t": entry_t, "tp1_t": tp1_t, "result_t": res_t}
    if res is not None:
        return {**out, "status": "cerrada", "result": res}
    if now_ms >= end:
        return {**out, "status": "cerrada", "result": "tp1" if tp1_t else ("expira" if entered else "sin_entrada"),
                "result_t": end}
    return {**out, "status": "abierta" if entered else "pendiente", "result": "tp1" if tp1_t else None}


def stats(rows: list[dict]) -> dict:
    """rows: filas operables con result/status. n = escenarios que llegaron a entrar y ya tienen resultado;
    aciertos = tp1 antes que stop (incluye tp2)."""
    def blank():
        return {"n": 0, "aciertos": 0}
    por = {k: blank() for k in NOMBRES}
    tot, pend, sin = blank(), 0, 0
    for r in rows:
        res = r.get("result")
        if res == "sin_entrada":
            sin += 1
        elif res in ("tp1", "tp2", "stop", "expira"):
            win = res in ("tp1", "tp2")
            for b in (tot, por.setdefault(r.get("scenario") or "principal", blank())):
                b["n"] += 1
                b["aciertos"] += int(win)
        if res is None or r.get("status") != "cerrada":
            pend += 1
    txt = (f"{tot['aciertos']} de {tot['n']} predicciones llegaron al objetivo" if tot["n"] else "aún sin historial")
    return {"n": tot["n"], "aciertos": tot["aciertos"], "por_escenario": por, "pendientes": pend, "sin_entrada": sin,
            "texto": txt}
