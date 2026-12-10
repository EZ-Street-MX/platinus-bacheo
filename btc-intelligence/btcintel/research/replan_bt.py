"""¿Cuándo debe la app reemplazar SOLA el plan de "Analizar ahora"? (docs/research/replan.md, pre-registro 2026-12-10).

Fase 1 (`planes`): en cada cierre 5m reconstruye el plan scalp con el CÓDIGO REAL de analizar.analizar y las entradas causales de
scalping_bt.entradas (klines 1m reales). Fase 2 (`informe`): simulación secuencial de una sola cuenta con las políticas P0..P3 y
controles al azar emparejados; resolución con scalping_bt._lado (+ invalidado por cierre 5m como analizar.seguir). Costos 12 bps i/v.
Uso: python3 -m btcintel.research.replan_bt planes dev ; python3 -m btcintel.research.replan_bt informe dev
     (fase "holdout" exige --abrir-holdout: solo tras la revisión del crítico, una vez).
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
VIDA = az.SCALP_VIDA_MIN
COSTO_PCT = sb.COSTO_BPS / 100                     # 0.12 % ida y vuelta
SIG_SALTO = 1.5                                     # P1: sigma15(ahora)/sigma15(creación) >= 1.5 o <= 1/1.5
DWELL_MS = 10 * 60_000                              # P2: permanencia mínima
DELTA_PCT = 0.05                                    # P2: mejora mínima del VE (% del nocional)
POLITICAS = ("P0", "P1", "P2", "P3")
ALFA = 0.05 / 3                                     # Bonferroni: 3 candidatas contra P0
CAMPOS = ("dir", "tipo", "entry", "stop", "tp1", "trigger", "vale", "soporte")


# ----------------------------------------------------------------------------- fase 1: planes cada 5 min
def resumir(p: dict, t0: int, px: float, sg15: float | None) -> dict:
    """Lo mínimo del plan para simular: escenarios, accionable (obedece NO ENTRES / vale no), guarda en ambos lados en t0."""
    escs = p.get("escenarios") or []
    acc = bool(escs) and not (p.get("no_entres") or (p.get("modo") == "direccional" and escs[0].get("vale") == "no"))
    imp = p.get("impulso")
    return {"t": int(t0), "px": float(px), "sg15": sg15, "acc": acc, "modo": p.get("modo"),
            "esc": [{k: e.get(k) for k in CAMPOS} for e in escs],
            "gL": bool(az.guarda(imp, 1)), "gS": bool(az.guarda(imp, -1))}


def _mes(mo: str) -> list[dict]:
    t0 = int(np.datetime64(mo + "-01", "ms").astype(np.int64))
    y, m = map(int, mo.split("-"))
    t1 = int(np.datetime64((f"{y + 1:04d}-01" if m == 12 else f"{y:04d}-{m + 1:02d}") + "-01", "ms").astype(np.int64))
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
    pre = f"{y - 1:04d}-{m + 10:02d}" if m <= 2 else f"{y:04d}-{m - 2:02d}"     # 2 meses de calentamiento (sesgo 1h)
    return gi._meses(pre, b)                                                     # nada posterior al fin de la fase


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
    """Resultado del plan adoptado en rec['t'] si se mantiene hasta el final (reglas P0): obj1/stop/caduca (scalping_bt._lado) o
    invalidado (cierre 5m posterior a la activación más allá de `soporte`, salida a ese cierre). no_act/nada = sin operación."""
    t0 = rec["t"]
    n = _idx(t0)
    rs = [(r, e) for e in rec["esc"] if (r := sb._lado(e, n, t0, VIDA))]
    if not rs:
        return {"res": "no_act", "t_fin": t0 + VIDA * 60_000, "r": np.nan, "pct": np.nan, "t_act": None}
    r, e = min(rs, key=lambda x: x[0]["t_act"])               # condicional: el primer lado activado cancela el otro
    v = {**r, "t_fin": int(t0 + r["min"] * 60_000), "e": e}
    if r["vale"] == "no":                                      # lado activado con NO ENTRES: no se opera (scalping_bt._plan)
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
    if ta is None or v["res"] in ("no_act", "nada"):
        return False
    return ta < tau or (v["e"].get("trigger") is not None and ta <= tau)


def salida(v: dict, tau: int) -> tuple[float, float]:
    """Salida a mercado al cierre 1m de tau (R, % del nocional), costos de ida y vuelta incluidos."""
    return _r_pct(v["dir"], v["ent"], v["risk"], v["cost"], float(A["c"][_idx(tau) - 1]))


# ----------------------------------------------------------------------------- políticas
def _prob_default(x, tp, st, lado, sg, hora):
    return pp.prob_tp_antes_stop(x, tp, st, lado, sg, 15, hora_utc=hora).get("prob")


def ve_pct(x: float, e: dict, sg: float | None, hora: int, prob_fn) -> float | None:
    """VE bruto (% del nocional) de un lado desde x: p_tp·|tp1−x|/x − p_stop·|x−stop|/x (masa sin resolver ≈ 0)."""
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
    return rec["esc"][0] if rec["modo"] == "direccional" and len(rec["esc"]) == 1 and rec["esc"][0].get("trigger") is None else None


def decide(pol: str, cur: dict, rec: dict, prob_fn=None, rng=None, q: float = 0.0) -> bool:
    """¿Reemplazar en rec['t'] el plan vigente cur = {rec, v}?"""
    if pol == "P0":
        return False
    if pol == "azar":
        return bool(rng.random() < q)
    tau, c, v = rec["t"], cur["rec"], cur["v"]
    dentro = abierto(v, tau)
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
def simular(recs: list[dict], pol: str, prob_fn=None, q: float = 0.0, seed: int = 0) -> dict:
    """Una cuenta: en cada cierre 5m, cierra lo terminado, aplica la política y adopta el plan de ese momento si no hay vigente."""
    rng = np.random.default_rng(seed)
    trades, cf, cambios, reemplazos, pasos = [], [], 0, 0, 0
    cur = None

    def cerrar(cur_):
        v = cur_["v"]
        if v["res"] not in ("no_act", "nada"):
            trades.append({"t": cur_["rec"]["t"], "t_fin": v["t_fin"], "r": float(v["r"]), "pct": float(v["pct"]), "res": v["res"]})

    for rec in recs:
        tau = rec["t"]
        if cur is not None and cur["v"]["t_fin"] <= tau:
            cerrar(cur)
            cur = None
        if cur is not None:
            pasos += 1
            if decide(pol, cur, rec, prob_fn, rng, q):
                v = cur["v"]
                s = salida(v, tau) if abierto(v, tau) else None
                if s is not None:
                    trades.append({"t": cur["rec"]["t"], "t_fin": tau, "r": s[0], "pct": s[1], "res": "reemplazo"})
                nv = vida_plan(rec) if rec["acc"] else None
                keep = 0.0 if v["res"] in ("no_act", "nada") else float(v["pct"])
                alt = (s[1] if s else 0.0) + (0.0 if nv is None or nv["res"] in ("no_act", "nada") else float(nv["pct"]))
                cf.append(alt - keep)
                reemplazos += 1
                cur = {"rec": rec, "v": nv} if nv is not None else None
                cambios += 1                                     # nuevo plan accionable o paso a NO ENTRES
                continue
        if cur is None and rec["acc"]:
            cur = {"rec": rec, "v": vida_plan(rec)}
            cambios += 1
    if cur is not None and cur["v"]["t_fin"] <= recs[-1]["t"] + PASO_MS:
        cerrar(cur)
    return {"pol": pol, "trades": trades, "cf": np.array(cf), "cambios": cambios, "reemplazos": reemplazos, "pasos_vigente": pasos}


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
    return {"pol": sim["pol"], "ops": len(tr), "exp_r_op": round(float(r.mean()), 4) if len(r) else None,
            "exp_pct_op": round(float(pc.mean()), 4) if len(pc) else None,
            "r_h": round(float(r.sum() / horas), 4), "pct_h": round(float(pc.sum() / horas), 5),
            "cambios_h": round(sim["cambios"] / horas, 3), "reemplazos_h": round(sim["reemplazos"] / horas, 3),
            "reemplazos": sim["reemplazos"],
            "cf_mejor_pct": round(100 * float(np.mean(cf > 0)), 1) if len(cf) else None,
            "cf_dif_media_pct": round(float(cf.mean()), 4) if len(cf) else None,
            "dd_max_r": round(float(np.max(np.maximum.accumulate(cum) - cum)), 1), "peor_racha": racha,
            "por_res": {k: sum(1 for x in tr if x["res"] == k) for k in ("obj1", "stop", "caduca", "invalidado", "reemplazo")},
            "horas": round(horas, 1)}


def boot_dif(a: dict, b: dict, recs: list[dict], campo: str = "r", alfa: float = ALFA, n_boot: int = 3000, seed: int = 0) -> list:
    """IC (1-alfa) de [campo/h(b) − campo/h(a)] por bootstrap de bloques de 1 día (mismos días para ambos)."""
    u, hrs = _dias(recs)
    sums = []
    for s in (a, b):
        dd = np.array([x["t"] // 86_400_000 for x in s["trades"]], np.int64)
        k = np.searchsorted(u, dd)
        sums.append(np.bincount(k, np.array([x[campo] for x in s["trades"]], float), len(u)))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(u), (n_boot, len(u)))
    h = hrs[idx].sum(1)
    dif = (sums[1][idx].sum(1) - sums[0][idx].sum(1)) / h
    pt = (sums[1].sum() - sums[0].sum()) / hrs.sum()
    return [round(float(pt), 5), round(float(np.percentile(dif, 100 * alfa / 2)), 5), round(float(np.percentile(dif, 100 * (1 - alfa / 2))), 5)]


def informe(fase: str = "dev", n_azar: int = 20) -> dict:
    recs = pickle.loads((CACHE / f"replan_planes_{fase}.pkl").read_bytes())
    recs.sort(key=lambda r: r["t"])
    gi._init(_meses_carga(fase))
    sims = {p: simular(recs, p) for p in POLITICAS}
    out = {"fase": fase, "origenes": len(recs), "acc_pct": round(100 * float(np.mean([r["acc"] for r in recs])), 1), "politicas": {}}
    m0 = metricas(sims["P0"], recs)
    for p in POLITICAS:
        m = metricas(sims[p], recs)
        if p != "P0":
            m["ic_r_h"] = boot_dif(sims["P0"], sims[p], recs, "r")
            m["ic_pct_h"] = boot_dif(sims["P0"], sims[p], recs, "pct")
            m["tope_cambios_h"] = round(min(2.0, 1.25 * m0["cambios_h"]), 3)
            m["pasa"] = bool(m["ic_r_h"][1] > 0 and m["cambios_h"] <= m["tope_cambios_h"])
            if sims[p]["reemplazos"]:
                q = sims[p]["reemplazos"] / max(sims[p]["pasos_vigente"], 1)
                az_r = [metricas(simular(recs, "azar", q=q, seed=s), recs)["r_h"] for s in range(n_azar)]
                m["azar_r_h_media"] = round(float(np.mean(az_r)), 4)
                m["azar_frac_mejor_o_igual"] = round(float(np.mean(np.array(az_r) >= m["r_h"])), 2)
        out["politicas"][p] = m
        print(p, json.dumps(m, ensure_ascii=False))
    gan = [p for p in POLITICAS[1:] if out["politicas"][p]["pasa"]]
    out["elegida"] = max(gan, key=lambda p: out["politicas"][p]["r_h"]) if gan else "P0"
    print("elegida:", out["elegida"])
    (CACHE / f"replan_{fase}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return out


if __name__ == "__main__":
    cmd, fase = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "dev")
    if fase == "holdout" and "--abrir-holdout" not in sys.argv:
        sys.exit("holdout sellado: solo tras la revisión del crítico, con --abrir-holdout (una vez).")
    planes(fase) if cmd == "planes" else informe(fase)
