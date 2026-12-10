"""¿Cuándo debe la app reemplazar SOLA el plan de "Analizar ahora"? (docs/research/replan.md, 2026-12-10).

Fase 1 (`planes`): en cada cierre 5m reconstruye el plan scalp con el CÓDIGO REAL de analizar.analizar y las
entradas causales de scalping_bt.entradas (klines 1m reales). Fase 2 (`informe`): simulación secuencial de una
cuenta con P_null, P0..P3, P_seg y controles al azar; resolución con scalping_bt._lado
(condicional al cierre 5m, como analizar.seguir) + invalidado por cierre 5m. Costos 12 bps ida y vuelta.
Uso: python3 -m btcintel.research.replan_bt planes dev ; python3 -m btcintel.research.replan_bt informe dev
     (fase "holdout" exige --abrir-holdout: una sola vez, y solo corre P_null, P0 y P_seg).
"""
from __future__ import annotations

import json
import pickle
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from .. import analizar as az
from .. import primer_paso as pp
from . import guarda_impulso as gi
from . import scalping_bt as sb

A = gi.A
CACHE = Path(__file__).resolve().parents[2] / ".cache"
FASES = {"dev": ("2025-01", "2026-05"), "holdout": ("2026-06", "2026-11")}
PASO_MS = 5 * 60_000
TRIG_MS = 5 * 60_000                                # condicional: entra al cierre 5m que cruza (seguir)
VIDA = az.SCALP_VIDA_MIN
COSTO_PCT = sb.COSTO_BPS / 100                      # 0.12 % ida y vuelta
SIG_SALTO = 1.5                                     # P1: sigma15(ahora)/sigma15(creación) >= 1.5 o <= 1/1.5
DWELL_MS = 10 * 60_000                              # P2: permanencia mínima
DELTA_PCT = 0.05                                    # P2: mejora mínima del VE (% del nocional)
SEG_GAP_MS = 30 * 60_000                            # P_seg: espera tras stop/caducado/invalidado
SEG_PERDIDAS, SEG_R_DIA = 3, -3.0                   # P_seg: pausa hasta 00:00 UTC
POLITICAS = ("P0", "P1", "P2", "P3")
POL_HOLDOUT = ("P0", "Pseg")
ALFA = 0.05 / 3                                     # Bonferroni: 3 candidatas contra P0
ALFA_NULL = 0.05 / 2                                # P0 y P_seg contra P_null
CAMPOS = ("dir", "tipo", "entry", "stop", "tp1", "trigger", "vale", "soporte")
SIN_OP = ("no_act", "nada")


# ----------------------------------------------------------------------------- fase 1: planes cada 5 min
def resumir(p: dict, t0: int, px: float, sg15: float | None) -> dict:
    """Lo mínimo del plan para simular: escenarios, accionable (obedece NO ENTRES), guarda por lado."""
    escs = p.get("escenarios") or []
    vale_no = p.get("modo") == "direccional" and bool(escs) and escs[0].get("vale") == "no"
    acc = bool(escs) and not (p.get("no_entres") or vale_no)
    imp = p.get("impulso")
    return {"t": int(t0), "px": float(px), "sg15": sg15, "acc": acc, "modo": p.get("modo"),
            "esc": [{k: e.get(k) for k in CAMPOS} for e in escs],
            "gL": bool(az.guarda(imp, 1)), "gS": bool(az.guarda(imp, -1))}


def _mes(mo: str) -> list[dict]:
    t0 = int(np.datetime64(mo + "-01", "ms").astype(np.int64))
    y, m = map(int, mo.split("-"))
    sig = f"{y + 1:04d}-01" if m == 12 else f"{y:04d}-{m + 1:02d}"
    t1 = int(np.datetime64(sig + "-01", "ms").astype(np.int64))
    out = []
    for t in range(t0, t1, PASO_MS):
        ent = sb.entradas(t)
        if ent is None:
            continue
        n, px, sesgo, flujo, kw, sg = ent
        p = az.analizar(px, sesgo, flujo, modo_plan="scalp", **kw)
        if p.get("disponible"):
            out.append(resumir(p, t, px, sg.get(15)))
    return out


def _meses_carga(fase: str) -> list[str]:
    a, b = FASES[fase]
    y, m = map(int, a.split("-"))
    pre = f"{y - 1:04d}-{m + 10:02d}" if m <= 2 else f"{y:04d}-{m - 2:02d}"     # 2 meses de calentamiento
    return gi._meses(pre, b)                                                     # nada posterior a la fase


def planes(fase: str) -> Path:
    a, b = FASES[fase]
    with Pool(4, initializer=sb._init, initargs=(_meses_carga(fase),)) as pool:
        recs = [r for rr in pool.map(_mes, gi._meses(a, b)) for r in rr]
    out = CACHE / f"replan_planes_{fase}.pkl"
    CACHE.mkdir(exist_ok=True)
    out.write_bytes(pickle.dumps(recs))
    print(len(recs), "planes ->", out)
    return out


# ----------------------------------------------------------------------------- resolución (reglas P0)
def _idx(t: int) -> int:
    return int(np.searchsorted(A["t"], t))


def _r_pct(d: int, ent: float, risk: float, cost: float, px: float) -> tuple[float, float]:
    g = d * (px - ent)
    return (g - cost) / (risk + cost), (g - cost) / ent * 100


def vida_plan(rec: dict) -> dict:
    """Resultado del plan adoptado en rec['t'] si se mantiene hasta el final (reglas P0): obj1/stop/caduca
    (scalping_bt._lado, condicional al cierre 5m) o invalidado (cierre 5m posterior a la activación más allá
    de `soporte`, salida a ese cierre). no_act/nada = sin operación."""
    t0 = rec["t"]
    n = _idx(t0)
    rs = [(r, e) for e in rec["esc"] if (r := sb._lado(e, n, t0, VIDA, TRIG_MS))]
    if not rs:
        return {"res": "no_act", "t_fin": t0 + VIDA * 60_000, "r": np.nan, "pct": np.nan, "t_act": None}
    r, e = min(rs, key=lambda x: x[0]["t_act"])               # condicional: el primer lado activado gana
    v = {**r, "t_fin": int(t0 + r["min"] * 60_000), "e": e}
    if r["vale"] == "no":                                      # lado activado con NO ENTRES: no se opera
        return {**v, "res": "nada", "t_fin": int(r["t_act"]), "r": np.nan, "pct": np.nan}
    sop, d = e.get("soporte"), r["dir"]
    if sop is None or r["risk"] <= 0:
        return v
    T, C = A["t"], A["c"]
    j0, j1 = max(_idx(r["t_act"]) - 1, 0), _idx(v["t_fin"])
    tc = T[j0:j1] + 60_000
    ok = (tc % PASO_MS == 0) & (tc > r["t_act"]) & (tc < v["t_fin"]) & (d * (C[j0:j1] - sop) < 0)
    if ok.any():
        j = j0 + int(np.flatnonzero(ok)[0])
        rr, pc = _r_pct(d, r["ent"], r["risk"], r["cost"], float(C[j]))
        v.update(res="invalidado", t_fin=int(T[j] + 60_000), r=rr, pct=pc)
    return v


def abierto(v: dict, tau: int) -> bool:
    """¿La operación del plan está dentro en tau (antes de su final)?"""
    ta = v.get("t_act")
    if ta is None or v["res"] in SIN_OP:
        return False
    return ta < tau or (v["e"].get("trigger") is not None and ta <= tau)


def salida(v: dict, tau: int) -> tuple[float, float]:
    """Salida a mercado al cierre 1m de tau (R, % del nocional), costos de ida y vuelta incluidos."""
    return _r_pct(v["dir"], v["ent"], v["risk"], v["cost"], float(A["c"][_idx(tau) - 1]))


# ----------------------------------------------------------------------------- políticas
def _prob_default(x, tp, st, lado, sg, hora):
    return pp.prob_tp_antes_stop(x, tp, st, lado, sg, 15, hora_utc=hora).get("prob")


def ve_pct(x: float, e: dict, sg: float | None, hora: int, prob_fn) -> float | None:
    """VE bruto (% del nocional) desde x: p_tp·|tp1−x|/x − p_stop·|x−stop|/x (masa sin resolver ≈ 0)."""
    if not sg:
        return None
    d, tp, st = e["dir"], e["tp1"], e["stop"]
    if not (d * (tp - x) > 0 and d * (x - st) > 0):
        return None
    lado, opp = ("long", "short") if d > 0 else ("short", "long")
    p1, p2 = prob_fn(x, tp, st, lado, sg, hora), prob_fn(x, st, tp, opp, sg, hora)
    if p1 is None or p2 is None:
        return None
    return (p1 * abs(tp - x) - p2 * abs(x - st)) / x * 100


def _direccional(rec: dict) -> dict | None:
    """Escenario único sin trigger (plan direccional), si lo es."""
    e = rec["esc"][0] if rec["esc"] else None
    return e if rec["modo"] == "direccional" and len(rec["esc"]) == 1 and e.get("trigger") is None else None


def _x_entrada(rec: dict, e: dict) -> float:
    return float(A["c"][_idx(rec["t"]) - 1]) if e.get("tipo") == "mercado" else float(e["entry"])


def ve_neto_nuevo(rec: dict, prob_fn=None) -> float | None:
    """P_seg: VE neto (% del nocional, tras 0.12 %) del plan direccional nuevo; None si no hay."""
    e = _direccional(rec)
    if e is None:
        return None
    hora = int(rec["t"] // 3_600_000 % 24)
    vn = ve_pct(_x_entrada(rec, e), e, rec.get("sg15"), hora, prob_fn or _prob_default)
    return None if vn is None else vn - COSTO_PCT


def decide(pol: str, cur: dict, rec: dict, prob_fn=None, rng=None, q=0.0) -> bool:
    """¿Reemplazar en rec['t'] el plan vigente cur = {rec, v}? q: float (azar) o (q_abierto, q_pendiente)."""
    if pol in ("P0", "Pnull", "Pseg"):
        return False
    tau, c, v = rec["t"], cur["rec"], cur["v"]
    dentro = abierto(v, tau)
    if pol == "azar":
        return bool(rng.random() < q)
    if pol == "azar_salida":
        return tau - c["t"] >= DWELL_MS and bool(rng.random() < q[0 if dentro else 1])
    if pol == "P1":
        s0, s1 = c.get("sg15"), rec.get("sg15")
        if s0 and s1 and (s1 / s0 >= SIG_SALTO or s1 / s0 <= 1 / SIG_SALTO):
            return True
        e = _direccional(c)
        if e is not None and not dentro and e.get("tipo") != "mercado":
            n0, n1 = _idx(c["t"]), _idx(tau)
            if n1 > n0:
                ext = A["h"][n0:n1].max() if e["dir"] > 0 else A["l"][n0:n1].min()
                return bool(e["dir"] * (ext - e["tp1"]) >= 0)
        return False
    if pol == "P3":
        d = v["dir"] if dentro else ((_direccional(c) or {}).get("dir"))
        return bool(d and (rec["gL"] if d > 0 else rec["gS"]))
    if pol == "P2":
        if tau - c["t"] < DWELL_MS:
            return False
        prob_fn = prob_fn or _prob_default
        hora = int(tau // 3_600_000 % 24)
        sg, px = rec.get("sg15"), float(A["c"][_idx(tau) - 1])
        if dentro:
            vh, costo_h = ve_pct(px, v["e"], sg, hora, prob_fn), 0.0
        else:
            e = _direccional(c)
            if e is None:
                return False
            vh, costo_h = ve_pct(float(e["entry"]), e, sg, hora, prob_fn), COSTO_PCT
        if vh is None:
            return False
        if rec["acc"]:
            en = _direccional(rec)
            if en is None:
                return False
            vn = ve_pct(px if en.get("tipo") == "mercado" else float(en["entry"]), en, sg, hora, prob_fn)
            if vn is None:
                return False
            nuevo = vn - COSTO_PCT
        else:
            nuevo = 0.0                                          # NO ENTRES: cancelar / salir
        return bool(nuevo - (vh - costo_h) >= DELTA_PCT)
    raise ValueError(pol)


# ----------------------------------------------------------------------------- simulación secuencial
def simular(recs: list[dict], pol: str, prob_fn=None, q=0.0, seed: int = 0) -> dict:
    """Una cuenta: en cada cierre 5m cierra lo terminado, aplica la política y, sin plan vigente,
    adopta el de ese momento (P_null nunca; P_seg solo con VE neto > 0, fuera de espera y pausa).
    Cuenta pasos por estado (para emparejar controles al azar)."""
    rng = np.random.default_rng(seed)
    trades, cf = [], []
    k = {"cambios": 0, "reemplazos": 0, "pasos": 0, "rep_ab": 0, "rep_pe": 0, "eleg_ab": 0, "eleg_pe": 0}
    seg = {"dia": None, "racha": 0, "r_dia": 0.0, "pausa": None, "fin": None}
    cur = None

    def anotar(tr: dict) -> None:                                # P_seg: rachas y R del día UTC del cierre
        trades.append(tr)
        dia = tr["t_fin"] // 86_400_000
        if dia != seg["dia"]:
            seg.update(dia=dia, racha=0, r_dia=0.0)
        seg["racha"] = seg["racha"] + 1 if tr["r"] < 0 else (0 if tr["r"] > 0 else seg["racha"])
        seg["r_dia"] += tr["r"]
        if seg["racha"] >= SEG_PERDIDAS or seg["r_dia"] <= SEG_R_DIA:
            seg["pausa"] = dia

    def cerrar(cur_: dict) -> None:
        v = cur_["v"]
        if v["res"] not in SIN_OP:
            anotar({"t": cur_["rec"]["t"], "t_fin": v["t_fin"], "r": float(v["r"]), "pct": float(v["pct"]),
                    "res": v["res"]})
        seg["fin"] = v["t_fin"] if v["res"] != "obj1" else None

    def adopta(rec: dict) -> bool:
        if not rec["acc"] or pol == "Pnull":
            return False
        if pol != "Pseg":
            return True
        if seg["pausa"] == rec["t"] // 86_400_000:
            return False
        if seg["fin"] is not None and rec["t"] - seg["fin"] < SEG_GAP_MS:
            return False
        vn = ve_neto_nuevo(rec, prob_fn)
        return vn is not None and vn > 0

    for rec in recs:
        tau = rec["t"]
        if cur is not None and cur["v"]["t_fin"] <= tau:
            cerrar(cur)
            cur = None
        if cur is not None:
            k["pasos"] += 1
            dentro = abierto(cur["v"], tau)
            if tau - cur["rec"]["t"] >= DWELL_MS:
                k["eleg_ab" if dentro else "eleg_pe"] += 1
            if decide(pol, cur, rec, prob_fn, rng, q):
                v = cur["v"]
                s = salida(v, tau) if dentro else None
                if s is not None:
                    anotar({"t": cur["rec"]["t"], "t_fin": tau, "r": s[0], "pct": s[1], "res": "reemplazo"})
                nv = vida_plan(rec) if rec["acc"] and pol != "azar_salida" else None
                keep = 0.0 if v["res"] in SIN_OP else float(v["pct"])
                alt = (s[1] if s else 0.0) + (0.0 if nv is None or nv["res"] in SIN_OP else float(nv["pct"]))
                cf.append(alt - keep)
                k["reemplazos"] += 1
                k["rep_ab" if dentro else "rep_pe"] += 1
                k["cambios"] += 1                                # nuevo plan accionable o paso a NO ENTRES
                cur = {"rec": rec, "v": nv} if nv is not None else None
                continue
        if cur is None and adopta(rec):
            cur = {"rec": rec, "v": vida_plan(rec)}
            k["cambios"] += 1
    if cur is not None and cur["v"]["t_fin"] <= recs[-1]["t"] + PASO_MS:
        cerrar(cur)
    return {"pol": pol, "trades": trades, "cf": np.array(cf), **k}


def _dias(recs: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    d = np.array([r["t"] // 86_400_000 for r in recs], np.int64)
    u, cnt = np.unique(d, return_counts=True)
    return u, cnt * PASO_MS / 3_600_000                    # horas observadas por día


def metricas(sim: dict, recs: list[dict]) -> dict:
    tr = sim["trades"]
    horas = len(recs) * PASO_MS / 3_600_000
    r = np.array([x["r"] for x in sorted(tr, key=lambda x: x["t_fin"])])
    pc = np.array([x["pct"] for x in tr])
    cum = np.cumsum(r) if len(r) else np.zeros(1)
    racha = cur = 0
    for x in r:
        cur = cur + 1 if x < 0 else 0
        racha = max(racha, cur)
    cf = sim["cf"]
    return {"pol": sim["pol"], "ops": len(tr), "ops_h": round(len(tr) / horas, 4),
            "exp_r_op": round(float(r.mean()), 4) if len(r) else None,
            "exp_pct_op": round(float(pc.mean()), 4) if len(pc) else None,
            "r_h": round(float(r.sum() / horas), 4), "pct_h": round(float(pc.sum() / horas), 5),
            "tiempo_con_plan_pct": round(100 * sim["pasos"] / len(recs), 2),
            "cambios_h": round(sim["cambios"] / horas, 3), "reemplazos": sim["reemplazos"],
            "reemplazos_h": round(sim["reemplazos"] / horas, 3),
            "rep_abierto": sim["rep_ab"], "rep_pendiente": sim["rep_pe"],
            "cf_mejor_pct": round(100 * float(np.mean(cf > 0)), 1) if len(cf) else None,
            "cf_dif_media_pct": round(float(cf.mean()), 4) if len(cf) else None,
            "dd_max_r": round(float(np.max(np.maximum.accumulate(cum) - cum)), 1), "peor_racha": racha,
            "por_res": {s: sum(1 for x in tr if x["res"] == s)
                        for s in ("obj1", "stop", "caduca", "invalidado", "reemplazo")},
            "horas": round(horas, 1)}


def boot_dif(a: dict, b: dict, recs: list[dict], campo: str = "r", alfa: float = ALFA, n_boot: int = 3000,
             seed: int = 0) -> list:
    """IC (1-alfa) de [campo/h(b) − campo/h(a)] por bootstrap de bloques de 1 día (mismos días para ambos)."""
    u, hrs = _dias(recs)
    sums = []
    for s in (a, b):
        dd = np.array([x["t"] // 86_400_000 for x in s["trades"]], np.int64)
        k = np.clip(np.searchsorted(u, dd), 0, len(u) - 1)
        sums.append(np.bincount(k, np.array([x[campo] for x in s["trades"]], float), len(u)))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(u), (n_boot, len(u)))
    h = hrs[idx].sum(1)
    dif = (sums[1][idx].sum(1) - sums[0][idx].sum(1)) / h
    pt = (sums[1].sum() - sums[0].sum()) / hrs.sum()
    lo, hi = np.percentile(dif, [100 * alfa / 2, 100 * (1 - alfa / 2)])
    return [round(float(pt), 5), round(float(lo), 5), round(float(hi), 5)]


def informe(fase: str = "dev", n_azar: int = 20) -> dict:
    recs = pickle.loads((CACHE / f"replan_planes_{fase}.pkl").read_bytes())
    recs.sort(key=lambda r: r["t"])
    gi._init(_meses_carga(fase))
    pols = POLITICAS + ("Pseg",) if fase == "dev" else POL_HOLDOUT
    sims = {p: simular(recs, p) for p in ("Pnull",) + pols}
    acc = round(100 * float(np.mean([r["acc"] for r in recs])), 1)
    out = {"fase": fase, "origenes": len(recs), "acc_pct": acc, "politicas": {}}
    m0 = metricas(sims["P0"], recs)
    for p in pols:
        m = metricas(sims[p], recs)
        alfa_null = ALFA_NULL if p in POL_HOLDOUT else 0.05                 # P1..P3 vs P_null: descriptivo
        m["vs_null_r_h"] = boot_dif(sims["Pnull"], sims[p], recs, "r", alfa_null)
        if p in POL_HOLDOUT:
            m["mejor_que_null"] = bool(m["vs_null_r_h"][1] > 0)
        if p in POLITICAS[1:]:
            m["ic_r_h"] = boot_dif(sims["P0"], sims[p], recs, "r")
            m["ic_pct_h"] = boot_dif(sims["P0"], sims[p], recs, "pct")
            m["tope_cambios_h"] = round(min(2.0, 1.25 * m0["cambios_h"]), 3)
            m["pasa"] = bool(m["ic_r_h"][1] > 0 and m["cambios_h"] <= m["tope_cambios_h"])
            s = sims[p]
            if s["reemplazos"]:
                if p == "P2":                                   # salida al azar, misma tasa y mezcla
                    q = (s["rep_ab"] / max(s["eleg_ab"], 1), s["rep_pe"] / max(s["eleg_pe"], 1))
                    pol_az = "azar_salida"
                else:
                    pol_az, q = "azar", s["reemplazos"] / max(s["pasos"], 1)
                az_m = [metricas(simular(recs, pol_az, q=q, seed=sd), recs) for sd in range(n_azar)]
                az_r = np.array([x["r_h"] for x in az_m])
                m["azar"] = {"tipo": pol_az, "q": q, "r_h_media": round(float(az_r.mean()), 4),
                             "frac_mejor_o_igual": round(float(np.mean(az_r >= m["r_h"])), 2),
                             "rep_media": round(float(np.mean([x["reemplazos"] for x in az_m])), 1)}
        out["politicas"][p] = m
        print(p, json.dumps(m, ensure_ascii=False))
    if fase == "dev":
        gan = [p for p in POLITICAS[1:] if out["politicas"][p]["pasa"]]
        out["elegida_vs_P0"] = max(gan, key=lambda p: out["politicas"][p]["r_h"]) if gan else "ninguna"
    (CACHE / f"replan_{fase}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return out


if __name__ == "__main__":
    cmd, fase = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "dev")
    if fase == "holdout" and "--abrir-holdout" not in sys.argv:
        sys.exit("holdout sellado: solo tras la revisión del crítico, con --abrir-holdout (una vez).")
    planes(fase) if cmd == "planes" else informe(fase)
