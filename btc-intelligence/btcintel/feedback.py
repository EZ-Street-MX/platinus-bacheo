"""Aprendizaje honesto de errores y aciertos (docs/research/aprendizaje.md).

- Rango: cada proyección de cierre 1h/15m mostrada se guarda en SQLite y se resuelve con velas 1m reales al vencer;
  la cobertura reciente del abanico 10-90 ajusta el ancho con conformal adaptativo (Gibbs & Candès 2021), factor en [0.7, 1.5].
- Plan de Analizar: cada plan se guarda y se resuelve (stop / G1 / G2 / expiró, R neto, MFE/MAE) con velas 1m reales.
  Con n >= 30 resueltos, los pesos sesgo/flujo se ajustan con una regla bayesiana encogida hacia (0.6, 0.4) (prior = 30 trades).
Nada se inventa: sin muestra suficiente el factor es 1.0 y los pesos no cambian. Solo numpy + sqlite3.
"""
from __future__ import annotations

import json
import math
import os

import numpy as np

ALPHA = 0.20                  # abanico 10-90 -> cobertura nominal 80 %
GAMMA = 0.01                  # paso del conformal adaptativo (0.03 oscilaba 0.81-1.44 con modelo perfecto; auditoría)
F_MIN, F_MAX = 0.7, 1.5
N_MIN_RANGO = 100             # proyecciones resueltas mínimas para mover el factor
VENTANA = 2000                # proyecciones recientes con que se rehace el factor (simulado: cobertura 0.786-0.787 con abanico estrecho; modelo perfecto f p5-p95 0.91-1.12)
N_MIN_PLAN = 30               # planes resueltos mínimos para ajustar pesos
PRIOR_N = 30                  # fuerza del prior (en trades)
W0 = (0.6, 0.4)               # pesos actuales (sesgo, flujo)
W_LIM = (0.2, 0.8)            # cota del peso del sesgo (flujo = 1 - sesgo)
EXPIRA_MS = 4 * 3600_000      # un plan que no se resuelve en 4 h expira (marcado a mercado)
HORIZ_MS = {"5m": 300_000, "15m": 900_000, "1h": 3_600_000}   # 5m: el pronóstico que ve el usuario en la gráfica de 1m
ESPACIO_MS = {"5m": 300_000, "15m": 900_000, "1h": 1_800_000}      # separación mínima entre proyecciones guardadas (menos autocorrelación)
# Flag: ajustar pesos del plan en vivo. Apagado salvo que el backtest OOS lo respalde (docs/research/aprendizaje.md).
PLAN_ACTIVO = os.environ.get("BTCI_FB_PLAN", "0") == "1"

SCHEMA = """
CREATE TABLE IF NOT EXISTS fb_rango(id INTEGER PRIMARY KEY AUTOINCREMENT, t INTEGER, h TEXT, px REAL, lo REAL, hi REAL, med REAL,
    factor REAL, real REAL, dentro INTEGER, t_res INTEGER);
CREATE INDEX IF NOT EXISTS ix_fbr ON fb_rango(h, t);
CREATE TABLE IF NOT EXISTS fb_plan(id INTEGER PRIMARY KEY AUTOINCREMENT, plan_id INTEGER, t INTEGER, modo TEXT, dir INTEGER,
    tipo TEXT, hora INTEGER, s REAL, f REAL, entry REAL, stop REAL, tp1 REAL, tp2 REAL, trigger REAL, rr1 REAL, rr2 REAL,
    costo_bps REAL, resultado TEXT, r_net REAL, mfe REAL, mae REAL, t_open INTEGER, t_res INTEGER);
CREATE INDEX IF NOT EXISTS ix_fbp ON fb_plan(plan_id);
CREATE TABLE IF NOT EXISTS fb_prob(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, t INTEGER, prob REAL, dir INTEGER, entry REAL,
    tp1 REAL, stop REAL, umbral_pct REAL, horiz_ms INTEGER, y INTEGER, resultado TEXT, t_res INTEGER);
CREATE INDEX IF NOT EXISTS ix_fbq ON fb_prob(kind, t);
"""


def ensure(db) -> None:
    db.executescript(SCHEMA)
    cols = {r[1] for r in db.execute("PRAGMA table_info(fb_plan)").fetchall()}
    if "vida_min" not in cols:                 # vida del plan (scalping 30 min; NULL = EXPIRA_MS, planes previos)
        db.execute("ALTER TABLE fb_plan ADD COLUMN vida_min INTEGER")
        db.commit()


# ------------------------------------------------------------------ rango (conformal adaptativo)
def aci_factor(errs, alpha: float = ALPHA, gamma: float = GAMMA, n_min: int = N_MIN_RANGO) -> float:
    """Factor multiplicativo del ancho. errs[i]=1 si el real cayó FUERA del abanico mostrado (en orden temporal).
    log f += gamma*(err - alpha): más fallos de lo nominal -> ensancha; menos -> estrecha. Acotado; 1.0 con n < n_min."""
    errs = list(errs)
    if len(errs) < n_min:
        return 1.0
    lf = 0.0
    lo, hi = math.log(F_MIN), math.log(F_MAX)
    for e in errs:
        lf = min(hi, max(lo, lf + gamma * (float(e) - alpha)))
    return math.exp(lf)


def rango_registrar(db, now: int, rango: dict | None, factores: dict | None = None) -> int:
    """Guarda la proyección de cierre 10/50/90 mostrada de cada horizonte (5m, 15m, 1h) si pasó el espacio mínimo."""
    n = 0
    for h in HORIZ_MS:
        c = (((rango or {}).get("horizontes") or {}).get(h) or {}).get("cierre")
        if not c or len(c) < 5 or not all(x == x for x in (c[0], c[2], c[4])):
            continue
        last = db.execute("SELECT MAX(t) FROM fb_rango WHERE h=?", (h,)).fetchone()[0]
        if last is not None and now - last < ESPACIO_MS[h]:
            continue
        px = (rango["horizontes"][h].get("px")) or c[2]
        db.execute("INSERT INTO fb_rango(t,h,px,lo,hi,med,factor) VALUES(?,?,?,?,?,?,?)",
                   (int(now), h, float(px), float(c[0]), float(c[4]), float(c[2]), float((factores or {}).get(h, 1.0))))
        n += 1
    if n:
        db.commit()
    return n


def rango_resolver(db, a1: dict, now: int) -> int:
    """Resuelve proyecciones vencidas con el cierre de la vela 1m que termina en t+h."""
    t, c = np.asarray(a1["t"]), np.asarray(a1["c"])
    n = 0
    for h, hm in HORIZ_MS.items():
        rows = db.execute("SELECT id,t,lo,hi FROM fb_rango WHERE h=? AND real IS NULL AND t+?<=?", (h, hm, now)).fetchall()
        for rid, t0, lo, hi in rows:
            ti = (t0 + hm) // 60_000 * 60_000 - 60_000      # última vela 1m cerrada en t0+h (t0 no está alineado al minuto)
            i = int(np.searchsorted(t, ti))
            if i >= len(t) or t[i] != ti:
                if t0 + hm < now - 2 * 86400_000 or (len(t) and t[0] > t0 + hm):
                    db.execute("UPDATE fb_rango SET real=-1, dentro=NULL, t_res=? WHERE id=?", (now, rid))   # hueco: no cuenta
                continue
            real = float(c[i])
            db.execute("UPDATE fb_rango SET real=?, dentro=?, t_res=? WHERE id=?", (real, int(lo <= real <= hi), now, rid))
            n += 1
    db.commit()
    return n


def rango_estado(db, h: str, ultimas: int = VENTANA) -> dict:
    rows = db.execute("SELECT dentro FROM fb_rango WHERE h=? AND dentro IS NOT NULL ORDER BY t DESC LIMIT ?", (h, ultimas)).fetchall()
    d = [r[0] for r in rows][::-1]
    n = len(d)
    rec = d[-100:]
    return {"n": n, "n_reciente": len(rec), "aciertos_recientes": int(sum(rec)), "cobertura_reciente": (round(sum(rec) / len(rec), 3) if len(rec) >= N_MIN_RANGO else None),
            "factor": round(aci_factor([1 - x for x in d]), 3), "nominal": 1 - ALPHA,
            "estado": "aprendiendo" if n < N_MIN_RANGO else "ajustando"}


def rango_factores(db) -> dict:
    return {h: rango_estado(db, h)["factor"] for h in HORIZ_MS}


# ------------------------------------------------------------------ plan: resolución con velas 1m
def resolver_lado(e: dict, a1: dict, t0: int, now: int, expira: int = EXPIRA_MS, cost_bps: float | None = None) -> dict | None:
    """Resuelve un escenario con velas 1m reales posteriores a t0. None = aún abierto (sin vencer).
    Devuelve {resultado: stop|g1|g2|expiro|no_activado, r_net, mfe, mae (en R), t_open, t_res}.
    Convención conservadora: si en una misma vela toca stop y objetivo, cuenta stop. Condicional: cierre 1m más allá del trigger."""
    t, h, l, c = (np.asarray(a1[k]) for k in ("t", "h", "l", "c"))
    d, entry, stop, tp1, tp2 = int(e["dir"]), float(e["entry"]), float(e["stop"]), float(e["tp1"]), float(e["tp2"])
    risk = abs(entry - stop)
    if risk <= 0:
        return {"resultado": "no_activado", "r_net": None, "mfe": None, "mae": None, "t_open": None, "t_res": now}
    cost = entry * (cost_bps if cost_bps is not None else float(e.get("costo_pct", 0.1)) * 100) / 1e4
    first = int(np.searchsorted(t, (t0 // 60_000 + 1) * 60_000))          # primera vela completa posterior al plan
    end = int(np.searchsorted(t, t0 + expira * 2 + 1))
    trig, tipo = e.get("trigger"), e.get("tipo")
    t_open, i = None, first
    cap = min(len(t), end)
    if tipo == "mercado" and trig is None:
        t_open, i = t0, first
    else:
        lim_end = min(cap, int(np.searchsorted(t, t0 + expira)))
        for j in range(first, lim_end):
            if trig is not None:
                hit = d * (c[j] - trig) > 0
            else:
                hit = (l[j] <= entry) if d > 0 else (h[j] >= entry)
            if hit:
                t_open, i = int(t[j]), (j + 1 if trig is not None else j)
                break
        if t_open is None:
            if now >= t0 + expira and len(t) and t[-1] + 60_000 >= t0 + expira:
                return {"resultado": "no_activado", "r_net": None, "mfe": None, "mae": None, "t_open": None, "t_res": now}
            return None
    rr1, rr2 = e["rr1"], e["rr2"]
    if trig is not None:                       # condicional: se entra al CIERRE que cruza el trigger, no al trigger (auditoría #39)
        entry = float(c[i - 1])
        risk = d * (entry - stop)
        if risk <= 0:
            return {"resultado": "no_activado", "r_net": None, "mfe": None, "mae": None, "t_open": None, "t_res": now}
        cost = entry * (cost_bps if cost_bps is not None else float(e.get("costo_pct", 0.1)) * 100) / 1e4
        rr1 = round((d * (tp1 - entry) - cost) / (risk + cost), 3)
        rr2 = round((d * (tp2 - entry) - cost) / (risk + cost), 3)
    fin = t_open + expira
    mfe = mae = 0.0
    hit1 = False
    for j in range(i, cap):
        if t[j] >= fin:
            break
        fav = d * ((h[j] if d > 0 else l[j]) - entry) / risk
        adv = d * ((l[j] if d > 0 else h[j]) - entry) / risk
        if d * (((l[j] if d > 0 else h[j])) - stop) <= 0:                  # stop primero
            mae = min(mae, adv)
            return {"resultado": "g1" if hit1 else "stop", "r_net": (rr1 if hit1 else -1.0), "mfe": round(mfe, 2),
                    "mae": round(mae, 2), "t_open": t_open, "t_res": int(t[j])}
        mfe, mae = max(mfe, fav), min(mae, adv)
        if d * ((h[j] if d > 0 else l[j]) - tp2) >= 0:
            return {"resultado": "g2", "r_net": rr2, "mfe": round(mfe, 2), "mae": round(mae, 2), "t_open": t_open, "t_res": int(t[j])}
        if d * ((h[j] if d > 0 else l[j]) - tp1) >= 0:
            hit1 = True
    if now < fin or (len(t) and t[-1] + 60_000 < fin):
        return None
    if hit1:
        return {"resultado": "g1", "r_net": rr1, "mfe": round(mfe, 2), "mae": round(mae, 2), "t_open": t_open, "t_res": int(fin)}
    k = int(np.searchsorted(t, fin)) - 1
    r = (d * (float(c[k]) - entry) - cost) / (risk + cost)
    return {"resultado": "expiro", "r_net": round(float(r), 3), "mfe": round(mfe, 2), "mae": round(mae, 2), "t_open": t_open, "t_res": int(fin)}


def resolver_plan(escs: list[dict], a1: dict, t0: int, now: int, expira: int = EXPIRA_MS) -> list[dict | None]:
    """Resuelve todos los escenarios; en un plan condicional solo cuenta el primero que se activa (el otro: 'cancelado').
    expira: vida del plan en ms (scalping: analizar.SCALP_VIDA_MIN; por defecto 4 h)."""
    res = [resolver_lado(e, a1, t0, now, expira) for e in escs]
    if len(escs) > 1 and all(escs[k].get("trigger") is not None for k in range(len(escs))):
        op = [(r["t_open"], k) for k, r in enumerate(res) if r and r.get("t_open") is not None]
        if op:
            win = min(op)[1]
            for k in range(len(res)):
                if k != win:
                    res[k] = {"resultado": "cancelado", "r_net": None, "mfe": None, "mae": None, "t_open": None, "t_res": now}
    return res


def plan_guardar(db, plan: dict | None) -> int:
    """Persiste un plan de Analizar (un renglón por escenario). Idempotente por plan_id."""
    if not plan or not plan.get("disponible"):
        return 0
    pid = int(plan.get("id") or plan.get("t") or 0)
    if db.execute("SELECT 1 FROM fb_plan WHERE plan_id=?", (pid,)).fetchone():
        return 0
    comp = plan.get("componentes") or {}
    hora = int((int(plan.get("t") or pid) // 3600_000) % 24)                  # hora UTC
    ensure(db)
    vida = int(plan["vida_min"]) if plan.get("vida_min") else None
    for e in plan["escenarios"]:
        db.execute("INSERT INTO fb_plan(plan_id,t,modo,dir,tipo,hora,s,f,entry,stop,tp1,tp2,trigger,rr1,rr2,costo_bps,vida_min) "
                   "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (pid, int(plan.get("t") or pid), plan.get("modo"), e["dir"], e.get("tipo"), hora, comp.get("sesgo"), comp.get("flujo"),
                    e["entry"], e["stop"], e["tp1"], e["tp2"], e.get("trigger"), e["rr1"], e["rr2"], float(e.get("costo_pct", 0.1)) * 100, vida))
    db.commit()
    return len(plan["escenarios"])


def plan_resolver(db, a1: dict, now: int) -> int:
    """Resuelve planes pendientes con velas 1m; guarda resultado, R neto, MFE/MAE."""
    ensure(db)
    pend = db.execute("SELECT plan_id, t, MAX(vida_min) FROM fb_plan WHERE resultado IS NULL AND t < ? GROUP BY plan_id, t",
                      (now - 60_000,)).fetchall()
    n = 0
    cols = ("id", "dir", "tipo", "entry", "stop", "tp1", "tp2", "trigger", "rr1", "rr2", "costo_bps")
    for pid, t0, vida in pend:
        rows = db.execute(f"SELECT {','.join(cols)} FROM fb_plan WHERE plan_id=? ORDER BY id", (pid,)).fetchall()
        escs = [dict(zip(cols, r), costo_pct=r[10] / 100) for r in rows]
        res = resolver_plan(escs, a1, t0, now, int(vida) * 60_000 if vida else EXPIRA_MS)
        if len(a1["t"]) == 0:
            continue
        for e, r in zip(escs, res):
            if r is None:
                continue
            db.execute("UPDATE fb_plan SET resultado=?, r_net=?, mfe=?, mae=?, t_open=?, t_res=? WHERE id=?",
                       (r["resultado"], r["r_net"], r["mfe"], r["mae"], r["t_open"], r["t_res"], e["id"]))
            n += 1
    db.commit()
    return n


# ------------------------------------------------------------------ probabilidades mostradas: prob_tp1 del plan y semáforo
# kind='tp1': P(tocar tp1 antes que stop) del plan (solo planes a mercado; límite/condicional no empiezan en el precio mostrado).
# kind='sem': P(rango 15m >= umbral) del semáforo. y=1/0, y=-1 = hueco de datos (no cuenta).
N_MIN_CAL = 100               # resueltas mínimas para juzgar calibración
N_MIN_BIN = 20                # muestra mínima por bin para poder declarar "descalibrado"
VENT_CAL = 300                # solo las últimas N resueltas cuentan (permite recuperarse tras reentrenar)
BINS_CAL = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0001)
ESPACIO_SEM_MS = 900_000
KINDS = ("tp1", "sem")


def prob_plan_registrar(db, plan: dict | None) -> int:
    """Guarda plan["prob_tp1"] (prob, tp1, stop, lado, horizonte, t) del escenario principal si es a mercado. Idempotente por t."""
    pt = (plan or {}).get("prob_tp1")
    escs = (plan or {}).get("escenarios") or []
    if not plan or not plan.get("disponible") or not pt or pt.get("prob") is None or not escs:
        return 0
    e = escs[0]
    if e.get("tipo") != "mercado" or e.get("trigger") is not None or not e.get("dir"):
        return 0
    t = int(plan.get("t") or plan.get("id") or 0)
    if db.execute("SELECT 1 FROM fb_prob WHERE kind='tp1' AND t=?", (t,)).fetchone():
        return 0
    db.execute("INSERT INTO fb_prob(kind,t,prob,dir,entry,tp1,stop,horiz_ms) VALUES('tp1',?,?,?,?,?,?,?)",
               (t, float(pt["prob"]), int(e["dir"]), float(e["entry"]), float(e["tp1"]), float(e["stop"]),
                int(pt.get("horizonte_min") or 60) * 60_000))
    db.commit()
    return 1


def sem_registrar(db, now: int, sem: dict | None) -> int:
    """Guarda la prob del semáforo (espaciado 15 min)."""
    if not sem or sem.get("prob") is None or sem.get("umbral_pct") is None:
        return 0
    last = db.execute("SELECT MAX(t) FROM fb_prob WHERE kind='sem'").fetchone()[0]
    if last is not None and now - last < ESPACIO_SEM_MS:
        return 0
    hm = int(sem.get("horizonte_min") or 15) * 60_000
    db.execute("INSERT INTO fb_prob(kind,t,prob,umbral_pct,horiz_ms) VALUES('sem',?,?,?,?)", (int(now), float(sem["prob"]), float(sem["umbral_pct"]), hm))
    db.commit()
    return 1


def resolver_tp1(a1: dict, t0: int, now: int, d: int, tp1: float, stop: float, hm: int) -> tuple[int, str] | None:
    """(y, 'tp1'|'stop'|'ninguno') con velas 1m CERRADAS posteriores a t0 y dentro del horizonte; None = aún abierto; (-1,'hueco').
    t0 no alineado: primera vela completa = (t0//60000+1)*60000. Misma vela toca ambos -> stop (conservador)."""
    t, h, l = np.asarray(a1["t"]), np.asarray(a1["h"]), np.asarray(a1["l"])
    first = (t0 // 60_000 + 1) * 60_000
    last = (t0 + hm) // 60_000 * 60_000 - 60_000              # última vela 1m dentro del horizonte
    i0 = int(np.searchsorted(t, first))
    i1 = int(np.searchsorted(t, min(last, now - 60_000), side="right"))   # solo velas cerradas (t+60s <= now)
    for j in range(i0, i1):
        s_hit = (l[j] <= stop) if d > 0 else (h[j] >= stop)
        t_hit = (h[j] >= tp1) if d > 0 else (l[j] <= tp1)
        if s_hit:
            return 0, "stop"
        if t_hit:
            return 1, "tp1"
    if now >= last + 60_000:                                  # ventana completa ya cerrada
        if i1 > i0 and t[i1 - 1] >= last:
            return 0, "ninguno"
        if t0 + hm < now - 2 * 86400_000 or (len(t) and t[0] > first):
            return -1, "hueco"
    return None


def resolver_sem(a1: dict, t0: int, now: int, umbral_pct: float, hm: int = 900_000) -> int | None:
    """y=1 si el rango (max h - min l)/open de las hm/60000 velas 1m desde t0 (alineado al minuto hacia arriba) >= umbral. None = abierto."""
    t, o, h, l = (np.asarray(a1[k]) for k in ("t", "o", "h", "l"))
    n = hm // 60_000
    t0a = -(-t0 // 60_000) * 60_000
    if t0a + hm > now:
        return None
    i = int(np.searchsorted(t, t0a))
    if i + n > len(t) or t[i] != t0a or t[i + n - 1] != t0a + (n - 1) * 60_000:
        return -1 if (t0a + hm < now - 2 * 86400_000 or (len(t) and t[0] > t0a)) else None
    return int((h[i:i + n].max() - l[i:i + n].min()) / o[i] * 100 >= umbral_pct)


def prob_resolver(db, a1: dict, now: int) -> int:
    n = 0
    for pid, kind, t0, d, tp1, stop, um, hm in db.execute(
            "SELECT id,kind,t,dir,tp1,stop,umbral_pct,horiz_ms FROM fb_prob WHERE y IS NULL AND t < ?", (now - 60_000,)).fetchall():
        if kind == "tp1":
            r = resolver_tp1(a1, t0, now, d, tp1, stop, hm)
        else:
            y = resolver_sem(a1, t0, now, um, hm)
            r = None if y is None else (y, "ok" if y >= 0 else "hueco")
        if r is None:
            continue
        db.execute("UPDATE fb_prob SET y=?, resultado=?, t_res=? WHERE id=?", (r[0], r[1], now, pid))
        n += 1
    db.commit()
    return n


def calibracion(pairs: list[tuple[float, int]], n_min: int = N_MIN_CAL, bins=BINS_CAL, z: float = 1.96) -> dict:
    """pairs = [(prob prometida, y)] en orden temporal. n, Brier (vs. tasa base), por bin: prob media vs frecuencia observada + IC95 binomial
    de la prometida. n >= n_min y algún bin (n_bin >= N_MIN_BIN) con frecuencia fuera del IC95 -> 'descalibrado'; n < n_min -> 'aprendiendo n/n_min'."""
    pairs = [(float(p), int(y)) for p, y in pairs if y in (0, 1)][-VENT_CAL:]
    n = len(pairs)
    out = {"n": n, "aciertos": sum(y for _, y in pairs), "prob_media": None, "brier": None, "brier_base": None, "bins": [], "mostrar": True}
    if n:
        p = np.array([a for a, _ in pairs]); y = np.array([b for _, b in pairs], float)
        out["prob_media"] = round(float(p.mean()), 3)
        out["brier"] = round(float(((p - y) ** 2).mean()), 4)
        out["brier_base"] = round(float(((y.mean() - y) ** 2).mean()), 4)
        for lo, hi in zip(bins[:-1], bins[1:]):
            m = (p >= lo) & (p < hi)
            k = int(m.sum())
            if not k:
                continue
            pm, fr = float(p[m].mean()), float(y[m].mean())
            se = math.sqrt(max(pm * (1 - pm), 0.02) / k)
            ic = [round(max(0.0, pm - z * se), 3), round(min(1.0, pm + z * se), 3)]
            out["bins"].append({"desde": lo, "hasta": min(hi, 1.0), "n": k, "prob_media": round(pm, 3), "freq": round(fr, 3), "ic95": ic,
                                "fuera": bool(k >= N_MIN_BIN and not ic[0] <= fr <= ic[1])})
    if n < n_min:
        out["estado"] = f"aprendiendo {n}/{n_min}"
    elif any(b["fuera"] for b in out["bins"]):
        out["estado"], out["mostrar"] = "descalibrado", False
    else:
        out["estado"] = "calibrado"
    return out


def prob_estado(db, kind: str) -> dict:
    rows = db.execute("SELECT prob,y FROM fb_prob WHERE kind=? AND y IN (0,1) ORDER BY t DESC LIMIT ?", (kind, VENT_CAL)).fetchall()
    out = calibracion(rows[::-1])
    out["pendientes"] = db.execute("SELECT COUNT(*) FROM fb_prob WHERE kind=? AND y IS NULL", (kind,)).fetchone()[0]
    return out


def reentreno_pedido(cal: dict) -> dict:
    """Flag para autotrain: {'pedir': bool, 'modelos': [...]} según calibración rota. tp1 -> rango/primer_paso; sem -> semaforo."""
    m = [{"tp1": "primer_paso", "sem": "semaforo"}[k] for k in KINDS if (cal.get(k) or {}).get("estado") == "descalibrado"]
    return {"pedir": bool(m), "modelos": m}


# ------------------------------------------------------------------ plan: aprendizaje de pesos
def _binom_p_peor(hits: int, n: int) -> float:
    """P(X <= hits | n, 0.5): p unilateral de acertar tan poco como el azar."""
    if n <= 0:
        return 1.0
    if n > 80:                                                  # aproximación normal con corrección de continuidad
        return 0.5 * math.erfc(-((hits + 0.5 - n / 2) / (math.sqrt(n) / 2)) / math.sqrt(2))
    return float(sum(math.comb(n, k) for k in range(hits + 1)) / 2 ** n)


def _hit(sign_c: float, d: int, r: float) -> bool:
    return (1 if sign_c > 0 else -1) == (d if r > 0 else -d)


def pesos_plan(trades: list[dict], w0=W0, prior_n: int = PRIOR_N, n_min: int = N_MIN_PLAN) -> dict:
    """trades: dicts con dir, s, f, r_net (resueltos y activados). Devuelve {pesos:(sesgo,flujo), estado, n, componentes}.
    Regla: acierto de cada componente = su signo coincidió con el lado ganador; posterior Beta(prior_n/2, prior_n/2) de acierto;
    objetivo = w0_sesgo + 1.5*(edge_sesgo - edge_flujo), penalización 0.10 al componente que acierta peor que el azar (p<0.05);
    mezcla encogida n/(n+prior_n) hacia el prior y cota [0.2, 0.8]. n < n_min: no se mueve."""
    tr = [t for t in trades if t.get("r_net") is not None and abs(t["r_net"]) >= 0.1 and t.get("dir")]
    n = len(tr)
    out = {"n": n, "pesos": {"sesgo": w0[0], "flujo": w0[1]}, "componentes": {}}
    stats = {}
    for k in ("s", "f"):
        v = [(t[k], t["dir"], t["r_net"]) for t in tr if t.get(k) is not None and abs(t[k]) >= 0.02]
        hits = sum(_hit(a, d, r) for a, d, r in v)
        m = len(v)
        post = (hits + prior_n / 2) / (m + prior_n)
        stats[k] = {"n": m, "aciertos": hits, "acierto": round(hits / m, 3) if m else None, "edge": post - 0.5,
                    "peor_azar": m >= n_min and _binom_p_peor(hits, m) < 0.05}
    out["componentes"] = {"sesgo": stats["s"], "flujo": stats["f"]}
    if n < n_min:
        out["estado"] = f"aprendiendo {n}/{n_min}"
        return out
    tgt = w0[0] + 1.5 * (stats["s"]["edge"] - stats["f"]["edge"])
    tgt += (-0.10 if stats["s"]["peor_azar"] else 0.0) + (0.10 if stats["f"]["peor_azar"] else 0.0)
    ws = w0[0] + (n / (n + prior_n)) * (tgt - w0[0])
    ws = min(W_LIM[1], max(W_LIM[0], ws))
    out["pesos"] = {"sesgo": round(ws, 3), "flujo": round(1 - ws, 3)}
    out["estado"] = "ajustando" if PLAN_ACTIVO else f"medido n={n} (ajuste en vivo apagado: no probado OOS)"
    return out


def plan_trades(db, limit: int = 2000) -> list[dict]:
    rows = db.execute("SELECT dir,s,f,tipo,modo,hora,resultado,r_net,mfe,mae,t,plan_id FROM fb_plan WHERE r_net IS NOT NULL "
                      "AND resultado NOT IN ('cancelado','no_activado') ORDER BY t DESC LIMIT ?", (limit,)).fetchall()
    keys = ("dir", "s", "f", "tipo", "modo", "hora", "resultado", "r_net", "mfe", "mae", "t", "plan_id")
    return [dict(zip(keys, r)) for r in rows][::-1]


def pesos_vigentes(db) -> tuple[float, float] | None:
    """Pesos para analizar(): None (= defaults) salvo flag PLAN_ACTIVO y n >= 30."""
    if not PLAN_ACTIVO:
        return None
    p = pesos_plan(plan_trades(db))
    return (p["pesos"]["sesgo"], p["pesos"]["flujo"]) if p["estado"] == "ajustando" else None


def _seg(tr: list[dict], key) -> dict:
    g: dict = {}
    for t in tr:
        g.setdefault(key(t), []).append(t["r_net"])
    return {str(k): {"n": len(v), "acierto": round(sum(x > 0 for x in v) / len(v), 3), "exp_R": round(sum(v) / len(v), 3)}
            for k, v in sorted(g.items(), key=lambda kv: str(kv[0])) if len(v) >= 5}


def aprendizaje(db) -> dict:
    """snapshot["aprendizaje"]."""
    tr = plan_trades(db)
    p = pesos_plan(tr)
    n = len(tr)
    ganan = sum(t["r_net"] > 0 for t in tr)
    pend = db.execute("SELECT COUNT(DISTINCT plan_id) FROM fb_plan WHERE resultado IS NULL").fetchone()[0]
    ult = [{"t": t["t"], "dir": t["dir"], "tipo": t["tipo"], "modo": t["modo"], "resultado": t["resultado"], "r_net": t["r_net"],
            "mfe": t["mfe"], "mae": t["mae"]} for t in tr[-10:]][::-1]
    cal = {k: prob_estado(db, k) for k in KINDS}
    return {"rango": {h: rango_estado(db, h) for h in HORIZ_MS},
            "calibracion": cal, "reentreno": reentreno_pedido(cal),
            "plan": {"n": n, "aciertos": ganan, "exp_R": (round(sum(t["r_net"] for t in tr) / n, 3) if n >= N_MIN_PLAN else None),
                     "pendientes": pend, "pesos": p["pesos"], "estado": p["estado"], "componentes": p["componentes"],
                     "segmentos": ({"tipo_entrada": _seg(tr, lambda t: t["tipo"]), "modo": _seg(tr, lambda t: t["modo"]),
                                    "hora_utc": _seg(tr, lambda t: t["hora"] // 6 * 6)} if n >= N_MIN_PLAN else None),
                     "ajuste_activo": PLAN_ACTIVO},
            "ultimos": ult}


def snapshot_json(db) -> str:
    return json.dumps(aprendizaje(db))


# ------------------------------------------------------------------ backtests (python3 -m btcintel.feedback rango|plan)
def backtest_rango(symbol: str = "BTCUSDT", horizontes=("15m", "1h")) -> dict:
    """Walk-forward con datos reales 1m: cobertura 10-90 del cierre por año, con y sin factor conformal adaptativo."""
    from . import rangecast as rc
    from . import volmodel as vm
    from .research import range_bt as rb
    blk = rc.blocks(rb.load_bars(symbol))
    out = {}
    for name in horizontes:
        h = rc.HORIZONS[name]
        ds = rc.dataset(blk, h)
        o = ds["o"]
        per_day = 24 * 3600 * 1000 // (rc.STEP * vm.BLOCK_MS)
        s, step, gap = int(rb.START_MONTHS * 30 * per_day), rb.REFIT_DAYS * per_day, int(np.ceil(h / rc.STEP)) + 1
        qs, Rs, idx = [], [], []
        while s < len(o):
            e = min(s + step, len(o))
            m = rc.fit({k: (v[:s - gap] if isinstance(v, np.ndarray) else v) for k, v in ds.items()})
            if m is not None:
                te = np.arange(s, e)
                te = te[np.isfinite(ds["X"][te]).all(1)]
                sig = np.sqrt(vm.har_pred(ds["X"][te], m) * h)
                qs.append(np.outer(sig, m["qc"])); Rs.append(ds["R"][te]); idx.append(te)
            s = e
        q, R, ix = np.concatenate(qs), np.concatenate(Rs), np.concatenate(idx)
        yr = (blk["t"][o[ix]] // 31_556_952_000 + 1970).astype(int)
        errs_raw = (R < q[:, 0]) | (R > q[:, 4])
        f, fs, errs_adj = 1.0, [], []
        hist: list[int] = []
        for i in range(len(R)):                            # online: el factor usa solo errores ya resueltos (misma ventana que en vivo)
            fs.append(f)
            lo, hi = f * q[i, 0], f * q[i, 4]
            e = int(R[i] < lo or R[i] > hi)
            errs_adj.append(e)
            hist.append(e)
            f = aci_factor(hist[-VENTANA:])
        ea, fs = np.array(errs_adj, bool), np.array(fs)
        por = {int(y): {"n": int((yr == y).sum()), "cob_sin": round(1 - float(errs_raw[yr == y].mean()), 3),
                        "cob_con": round(1 - float(ea[yr == y].mean()), 3), "factor_medio": round(float(fs[yr == y].mean()), 3)}
               for y in sorted(set(yr))}
        pin = lambda qq: float(np.mean([rb.pinball(R, qq[:, j], p).mean() for j, p in zip((0, 4), (0.1, 0.9))]))  # noqa: E731
        qa = q * fs[:, None]
        out[name] = {"n": int(len(R)), "cob_sin": round(1 - float(errs_raw.mean()), 3), "cob_con": round(1 - float(ea.mean()), 3),
                     "pinball_sin": pin(q), "pinball_con": pin(qa), "por_ano": por}
    return out


def backtest_plan(meses: list[str], costo_bps: float = 10.0, paso_min: int = 60) -> dict:
    """Replay de analizar() (sin zonas micro) sobre 1m reales con PROXIES de sesgo (momentum 4h) y flujo (delta taker 15m),
    walk-forward: los pesos se aprenden solo de los planes propios ya resueltos. Compara exp_R OOS aprendiendo vs fijo (0.6/0.4)."""
    from .backtest.data import load_klines
    from . import analizar as az
    bars = load_klines("BTCUSDT", "1m", meses)
    t = np.array([b.t for b in bars], np.int64)
    h, l, c, dl, v = (np.array([getattr(b, k) for b in bars], float) for k in ("h", "l", "c", "delta", "v"))
    a1 = {"t": t, "h": h, "l": l, "c": c}
    tr_ = np.maximum(h - l, 1e-9)
    cs = np.cumsum(np.concatenate([[0], tr_]))
    dcs, vcs = np.cumsum(np.concatenate([[0], dl])), np.cumsum(np.concatenate([[0], v]))
    ev = []
    for i in range(300, len(t) - 600, paso_min):
        if t[i + 1] - t[i - 1] != 120_000 or t[i - 240] != t[i] - 240 * 60_000:
            continue
        px = float(c[i])
        atr = float((cs[i + 1] - cs[i - 14 * 5 + 1]) / 70 * 2.2)
        ret = c[i] / c[i - 240] - 1
        s = float(np.tanh(ret / max(atr / px * 8, 1e-6)))
        fl = float(np.clip((dcs[i + 1] - dcs[i - 14]) / max(vcs[i + 1] - vcs[i - 14], 1e-9) * 4, -1, 1))
        sides = {}
        for d in (1, -1):
            e = az.lado(d, px, [], atr, costo_bps)
            e["trigger"] = None
            e["costo_pct"] = costo_bps / 100
            r = resolver_lado(e, a1, int(t[i]) - 1, int(t[min(len(t) - 1, i + 1500)]) + 60_000)
            sides[d] = r
        if sides[1] and sides[-1] and sides[1]["r_net"] is not None and sides[-1]["r_net"] is not None:
            ev.append((int(t[i]), s, fl, sides[1]["r_net"], sides[-1]["r_net"], sides[1]["t_res"], sides[-1]["t_res"]))
    base, learn, wh = [], [], []
    mine: list[dict] = []
    for (t0, s, fl, rl, rs, tl, ts) in ev:
        sc0 = az.W_SESGO * s + az.W_FLUJO * fl
        if abs(sc0) >= az.UMBRAL_INCL:
            base.append((t0, rl if sc0 > 0 else rs))
        pend_ok = [x for x in mine if x["t_res"] <= t0]
        p = pesos_plan(pend_ok[-2000:])
        w = (p["pesos"]["sesgo"], p["pesos"]["flujo"])
        sc1 = w[0] * s + w[1] * fl
        if abs(sc1) >= az.UMBRAL_INCL:
            d = 1 if sc1 > 0 else -1
            r = rl if d > 0 else rs
            learn.append((t0, r))
            mine.append({"dir": d, "s": s, "f": fl, "r_net": r, "t_res": tl if d > 0 else ts})
        wh.append(w[0])
    out = {"n_origenes": len(ev), "pesos_sesgo_medio": round(float(np.mean(wh)), 3) if wh else None}
    for nm, arr in (("fijo", base), ("aprendiendo", learn)):
        r = np.array([x[1] for x in arr])
        out[nm] = {"n": int(len(r)), "exp_R": round(float(r.mean()), 4), "acierto": round(float((r > 0).mean()), 3),
                   "ic95": round(float(1.96 * r.std() / np.sqrt(len(r))), 4)}
    d = {x[0]: x[1] for x in learn}
    comunes = [(d[t0], r) for t0, r in base if t0 in d]
    dif = np.array([a - b for a, b in comunes]) if comunes else np.zeros(1)
    out["dif_exp_R"] = round(float(dif.mean()), 4)
    out["dif_ic95"] = round(float(1.96 * dif.std() / np.sqrt(len(dif))), 4)
    return out


if __name__ == "__main__":
    import sys
    what = sys.argv[1] if len(sys.argv) > 1 else "rango"
    if what == "rango":
        print(json.dumps(backtest_rango(), indent=1))
    else:
        ms = [f"{y}-{m:02d}" for y in (2023, 2024, 2025) for m in range(1, 13)]
        print(json.dumps(backtest_plan(ms), indent=1))
