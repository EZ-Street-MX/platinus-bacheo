"""Decisión automática del plan (regla P_seg, docs/research/replan.md "Regla en vivo"; DECISIONS 44).

El usuario no pulsa nada: en cada cierre 5m el motor decide si MUESTRA un plan nuevo. Reglas pre-registradas y evaluadas en dev y
holdout con klines reales (regenerar siempre = P0 pierde −0.07 a −0.08 R/h frente a no operar):
  1. Un plan vigente NUNCA se reemplaza a mitad de vida (P1/P3 sin evidencia); sale solo por stop/objetivo/invalidación/caducidad (seguir).
  2. Plan nuevo solo si es direccional y su VE calibrado (primer_paso 15 min) menos costos es > 0. Hoy no ocurre: estado normal NO ENTRES.
  3. Espera de 30 min tras stop/caducado/invalidado; pausa hasta las 00:00 UTC tras 3 pérdidas seguidas o −3 R en el día UTC.
Funciones puras + un dict de estado: sin red, sin LLM.
"""
from __future__ import annotations

GAP_MS = 30 * 60_000          # espera tras un plan terminado (no "vengarse" de la pérdida)
PERDIDAS_MAX = 3              # pérdidas seguidas -> pausa hasta 00:00 UTC
R_DIA_MIN = -3.0              # R acumulado en el día UTC -> pausa
HORIZ_MIN = 15                # horizonte de primer_paso usado para el VE (igual que el estudio)
DIA_MS = 86_400_000


def estado_nuevo() -> dict:
    return {"fin_t": None, "racha": 0, "dia": None, "r_dia": 0.0, "pausa_hasta": None, "plan_visto": None}


def _r_final(e: dict, px: float) -> float:
    """R del escenario terminado: objetivo = rr1, stop = −1, invalidado/caducado = marcado a mercado con el precio actual."""
    st = e.get("estado")
    if st in ("obj1", "obj2"):
        return float(e.get("rr1") or 0.0)
    if st == "stop":
        return -1.0
    if not e.get("t_abierto"):
        return 0.0                                     # nunca se activó: no hubo operación
    risk = abs(float(e["entry"]) - float(e["stop"]))
    return 0.0 if risk <= 0 else round(e["dir"] * (px - float(e["entry"])) / risk - float(e.get("costo_pct") or 0) * float(e["entry"]) / 100 / risk, 3)


def registrar_fin(est: dict, plan: dict, px: float, now: int) -> float | None:
    """Anota una sola vez el fin de un plan con entrada (racha, R del día, espera). Devuelve el R o None si ya estaba anotado."""
    if not plan or plan.get("no_entres") or plan.get("vigente", True) or est.get("plan_visto") == plan.get("id"):
        return None
    est["plan_visto"] = plan.get("id")
    act = [e for e in plan.get("escenarios") or [] if e.get("estado") != "cancelado"]
    r = sum(_r_final(e, px) for e in act if e.get("t_abierto") or e.get("estado") in ("obj1", "obj2", "stop"))
    dia = now // DIA_MS
    if est.get("dia") != dia:
        est["dia"], est["r_dia"] = dia, 0.0
    operado = any(e.get("t_abierto") for e in act)
    if operado:
        est["r_dia"] = round(est["r_dia"] + r, 3)
        est["racha"] = est["racha"] + 1 if r < 0 else 0
    est["fin_t"] = now
    if est["racha"] >= PERDIDAS_MAX or est["r_dia"] <= R_DIA_MIN:
        est["pausa_hasta"] = (dia + 1) * DIA_MS
    return r


def ve_neto_pct(e: dict, px: float, sigma15: float | None, hora_utc: int, prob_fn) -> float | None:
    """VE (% del nocional) desde la entrada: p_tp·|tp1−x| − p_stop·|x−stop|, menos costos. None si no hay prob. calibrada."""
    if not sigma15 or e.get("trigger") is not None:
        return None
    x = px if e.get("tipo") == "mercado" else float(e["entry"])
    d, tp, st = e["dir"], float(e["tp1"]), float(e["stop"])
    if not (d * (tp - x) > 0 and d * (x - st) > 0):
        return None
    lado, opp = ("long", "short") if d > 0 else ("short", "long")
    p1, p2 = prob_fn(x, tp, st, lado, sigma15, hora_utc), prob_fn(x, st, tp, opp, sigma15, hora_utc)
    if p1 is None or p2 is None:
        return None
    return round((p1 * abs(tp - x) - p2 * abs(x - st)) / x * 100 - float(e.get("costo_pct") or 0.12), 4)


def decidir(est: dict, plan: dict | None, px: float, sigma15: float | None, now: int, prob_fn) -> dict:
    """¿Se muestra automáticamente `plan` (recién calculado)? -> {"mostrar", "motivo", "ve_neto_pct"}."""
    if est.get("pausa_hasta") and now < est["pausa_hasta"]:
        return {"mostrar": False, "motivo": "Pausa hasta las 00:00 UTC: 3 pérdidas seguidas o −3 R hoy. Mejor no seguir operando.", "ve_neto_pct": None}
    if est.get("fin_t") and now - est["fin_t"] < GAP_MS:
        m = int((GAP_MS - (now - est["fin_t"])) // 60_000) + 1
        return {"mostrar": False, "motivo": f"Espera {m} min tras el último plan (evita entrar por impulso).", "ve_neto_pct": None}
    if not plan or not plan.get("disponible") or plan.get("no_entres") or plan.get("modo") == "posicion":
        return {"mostrar": False, "motivo": (plan or {}).get("frase") or "Sin plan con entrada.", "ve_neto_pct": None}
    escs = [e for e in plan.get("escenarios") or [] if e.get("estado") != "cancelado"]
    if len(escs) != 1 or escs[0].get("trigger") is not None:
        return {"mostrar": False, "motivo": "Solo hay planes condicionales: sin ventaja medida que cubra comisiones.", "ve_neto_pct": None}
    ve = ve_neto_pct(escs[0], px, sigma15, int(now // 3_600_000 % 24), prob_fn)
    if ve is None:
        return {"mostrar": False, "motivo": "Sin probabilidad calibrada para este plan.", "ve_neto_pct": None}
    if ve <= 0:
        return {"mostrar": False, "motivo": f"Ningún plan cubre las comisiones (valor esperado {ve:+.3f} % tras costos).", "ve_neto_pct": ve}
    return {"mostrar": True, "motivo": f"Valor esperado {ve:+.3f} % tras costos (calibrado).", "ve_neto_pct": ve}
