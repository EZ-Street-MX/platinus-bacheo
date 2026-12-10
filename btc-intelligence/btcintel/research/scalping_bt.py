"""Plan "hora" (previo) frente al modo scalping de analizar.py con klines 1m reales (docs/research/scalping.md).

Entradas por origen (cada `paso` min), reconstruidas como en guarda_impulso.py (sesgo 1h real, flujo de taker_buy de klines,
zonas micro 1m/5m, ATR 5m, sigma 15/60 min de primer_paso, velas para la guarda). Planes con el CÓDIGO REAL de analizar.analizar.
Resolución propia por primer toque (salida completa en obj. 1; stop gana si ambos caen en la misma vela 1m; límite: en la vela del
fill solo cuenta el stop; condicional: entra al CIERRE 1m que cruza el trigger). Sin tocar nada en la vida -> caduca, cierre a mercado.
Costos 12 bps ida y vuelta (0.06 %/lado taker) en TODAS las variantes.
Uso: python3 -m btcintel.research.scalping_bt 2025-01 2026-11 15   -> .cache/scalping.csv ; luego informe()
"""
from __future__ import annotations

import csv
import itertools
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from .. import analizar as az
from .. import micro_levels as ml
from .. import orderflow as of
from .. import primer_paso as pp
from . import guarda_impulso as gi

OUT = Path(__file__).resolve().parents[2] / ".cache" / "scalping.csv"
COSTO_BPS = 12.0
GRID = {"tp": (1.0, 1.5, 2.0, 2.5), "col": (0.1, 0.25, 0.5), "smin": (0.3, 0.5)}
COMBOS = list(itertools.product(GRID["tp"], GRID["col"], GRID["smin"]))
A = gi.A


def _nombre(k) -> str:
    return "s_%g_%g_%g" % k


def _lado(e: dict, n: int, t0: int, vida: int, paso_trig_ms: int = 60_000) -> dict | None:
    """Primer toque de un escenario. None = no se activó en la vida del plan.
    paso_trig_ms: el condicional entra al primer cierre múltiplo de este paso que cruza el trigger (300_000 = cierre 5m, como seguir)."""
    T, H, L, C = A["t"], A["h"], A["l"], A["c"]
    d, stop, tp1 = int(e["dir"]), float(e["stop"]), float(e["tp1"])
    lim = int(np.searchsorted(T, t0 + vida * 60_000))
    trig = e.get("trigger")
    if trig is not None:
        hit = np.flatnonzero((d * (C[n:lim] - trig) > 0) & ((T[n:lim] + 60_000) % paso_trig_ms == 0))
        if not len(hit):
            return None
        j = n + int(hit[0])
        ent, j0, t_open, chk = float(C[j]), j + 1, int(T[j]) + 60_000, None
    elif e["tipo"] == "mercado":
        ent, j0, t_open, chk = float(C[n - 1]), n, t0, None
    else:
        ent = float(e["entry"])
        hit = np.flatnonzero((L[n:lim] <= ent) if d > 0 else (H[n:lim] >= ent))
        if not len(hit):
            return None
        j = n + int(hit[0])
        j0, t_open, chk = j + 1, int(T[j]), j
    cost = ent * COSTO_BPS / 1e4
    risk = d * (ent - stop)
    out = {"t_act": t_open, "dir": d, "vale": e.get("vale"), "ent": ent, "risk": risk, "cost": cost}
    if risk <= 0:
        return {**out, "res": "stop", "r": -1.0, "pct": -cost / ent * 100, "min": (t_open - t0) / 60_000}
    R = lambda g: (g - cost) / (risk + cost)                                   # noqa: E731
    P = lambda g: (g - cost) / ent * 100                                       # noqa: E731
    if chk is not None and d * ((L[chk] if d > 0 else H[chk]) - stop) <= 0:
        return {**out, "res": "stop", "r": -1.0, "pct": P(-risk), "min": (int(T[chk]) + 60_000 - t0) / 60_000}
    if d * (tp1 - ent) <= 0:                                                    # ya pasó obj. 1 al entrar: sin recorrido
        return {**out, "res": "obj1", "r": R(0.0), "pct": P(0.0), "min": (t_open - t0) / 60_000}
    end = int(np.searchsorted(T, t_open + vida * 60_000))
    adv, fav = (L, H) if d > 0 else (H, L)
    s = np.flatnonzero(d * (adv[j0:end] - stop) <= 0)
    g = np.flatnonzero(d * (fav[j0:end] - tp1) >= 0)
    si, gi_ = (int(s[0]) if len(s) else 10 ** 9), (int(g[0]) if len(g) else 10 ** 9)
    if si <= gi_ and si < 10 ** 9:
        return {**out, "res": "stop", "r": -1.0, "pct": P(-risk), "min": (int(T[j0 + si]) + 60_000 - t0) / 60_000}
    if gi_ < 10 ** 9:
        gan = d * (tp1 - ent)
        return {**out, "res": "obj1", "r": R(gan), "pct": P(gan), "min": (int(T[j0 + gi_]) + 60_000 - t0) / 60_000}
    k = max(j0, end) - 1
    gan = d * (float(C[k]) - ent)
    return {**out, "res": "caduca", "r": R(gan), "pct": P(gan), "min": (int(T[k]) + 60_000 - t0) / 60_000}


def _plan(p: dict, n: int, t0: int, vida: int, obedece: bool) -> tuple:
    """(res, r, pct, min). res: nada (NO ENTRES / vale no) | no_act | obj1 | stop | caduca."""
    if obedece and (p.get("no_entres") or (p["modo"] == "direccional" and p["escenarios"][0].get("vale") == "no")):
        return ("nada", np.nan, np.nan, np.nan)
    rs = [r for e in p["escenarios"] if (r := _lado(e, n, t0, vida))]
    if not rs:
        return ("no_act", np.nan, np.nan, np.nan)
    r = min(rs, key=lambda x: x["t_act"])                                     # condicional: el primer lado activado cancela el otro
    if obedece and r["vale"] == "no":
        return ("nada", np.nan, np.nan, np.nan)
    return (r["res"], round(r["r"], 4), round(r["pct"], 5), r["min"])


def entradas(t0: int) -> tuple | None:
    """Entradas causales de analizar() en t0 (velas cerradas [:n]): (n, px, sesgo, flujo, kw, sg). None si faltan datos."""
    n = int(np.searchsorted(A["t"], t0))
    if n < 3600 or n + 600 > len(A["t"]) or A["t"][n - 1] != t0 - 60_000 or A["t"][n - 3600] != t0 - 3600 * 60_000:
        return None
    w = {k: v[n - 3600:n] for k, v in A.items()}
    px = float(w["c"][-1])
    k1h = int(np.searchsorted(gi.S["th"] + 3600_000, t0, side="right")) - 1
    if k1h < 24 * 30:
        return None
    sesgo = {"score": float(gi.S["score"][k1h]), "reasons": []}
    por_tf = {}
    for tf, m in (("1m", 1), ("5m", 5), ("15m", 15)):
        a = w if m == 1 else gi._agg_ok(w, m)
        a = {k: v[-240:] for k, v in a.items()}
        por_tf[tf] = of.compute_tf(a, now_ms=t0, tf_ms=m * 60_000, price=px)
    flujo = of.agregar(por_tf)
    w2 = {k: v[-2000:] for k, v in w.items()}
    micro = {tf: ml.compute_tf(tf, w2, t0) for tf in ("1m", "5m")}
    atr5 = ml._atr(ml._agg({k: v[-400:] for k, v in w.items()}, 5))
    atr5 = atr5 if atr5 == atr5 and atr5 > 0 else None
    b3 = {k: w[k][-3000:] for k in ("t", "h", "l", "c")}
    sg = {60: pp.sigma_horizonte(b3, 60), 15: pp.sigma_horizonte(b3, 15)}
    velas = {k: w[k][-1500:] for k in ("t", "o", "h", "l", "c")}
    kw = dict(micro=micro, atr5=atr5, costo_bps=COSTO_BPS, now_ms=t0, sigma_fn=lambda h: sg.get(h), velas=velas)
    return n, px, sesgo, flujo, kw, sg


def _origen(t0: int) -> dict | None:
    ent = entradas(t0)
    if ent is None:
        return None
    n, px, sesgo, flujo, kw, sg = ent
    atr5 = kw["atr5"]
    ph = az.analizar(px, sesgo, flujo, modo_plan="hora", **kw)
    if not ph.get("disponible"):
        return None
    row = {"t": t0, "d": ph["dir"], "modo": ph["modo"], "guarda": int(bool(ph.get("guarda"))), "sg15": sg[15],
           "atr5": atr5 or "", "tipo": ph["escenarios"][0]["tipo"]}
    e0 = ph["escenarios"][0]
    row["h_riesgo_pct"], row["h_tp1_pct"] = e0["riesgo_pct"], round(abs(e0["tp1"] - e0["entry"]) / e0["entry"] * 100, 4)
    for nm, vida, ob in (("h240", 240, False), ("h240ob", 240, True), ("h30", 30, False), ("h30ob", 30, True)):
        row.update(dict(zip((nm + "_res", nm + "_r", nm + "_pct", nm + "_min"), _plan(ph, n, t0, vida, ob))))
    for k in COMBOS:
        az.SCALP_TP_MAX_SIG, az.SCALP_COLCHON_SIG, az.SCALP_STOP_MIN_SIG = k
        ps = az.analizar(px, sesgo, flujo, modo_plan="scalp", **kw)
        nm = _nombre(k)
        row[nm + "_ne"] = int(bool(ps.get("no_entres")))
        es = ps["escenarios"][0]
        row[nm + "_riesgo_pct"], row[nm + "_tp1_pct"] = es["riesgo_pct"], round(abs(es["tp1"] - es["entry"]) / es["entry"] * 100, 4)
        row.update(dict(zip((nm + "_res", nm + "_r", nm + "_pct", nm + "_min"), _plan(ps, n, t0, az.SCALP_VIDA_MIN, True))))
        row.update(dict(zip((nm + "all_res", nm + "all_r", nm + "all_pct", nm + "all_min"), _plan(ps, n, t0, az.SCALP_VIDA_MIN, False))))
    return row


def _init(meses):
    gi._init(meses)
    az.prob_tp1 = lambda *a, **k: None                                         # accesorio, caro: no afecta niveles


def _mes(args) -> list[dict]:
    mo, paso = args
    t0 = int(np.datetime64(mo + "-01", "ms").astype(np.int64))
    y, m = map(int, mo.split("-"))
    t1 = int(np.datetime64((f"{y + 1:04d}-01" if m == 12 else f"{y:04d}-{m + 1:02d}") + "-01", "ms").astype(np.int64))
    return [r for t in range(t0, t1, paso * 60_000) if (r := _origen(t))]


def main(a: str, b: str, paso: int = 15) -> None:
    y, m = map(int, a.split("-"))
    pre = f"{y - 1:04d}-{m + 10:02d}" if m <= 2 else f"{y:04d}-{m - 2:02d}"
    with Pool(4, initializer=_init, initargs=(gi._meses(pre, b),)) as pool:
        rows = [r for rr in pool.map(_mes, [(mo, paso) for mo in gi._meses(a, b)]) for r in rr]
    keys = sorted({k for r in rows for k in r})
    OUT.parent.mkdir(exist_ok=True)
    with open(OUT, "w", newline="") as f:
        wr = csv.DictWriter(f, keys)
        wr.writeheader()
        wr.writerows(rows)
    print(len(rows), "orígenes ->", OUT)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 15)


# ----------------------------------------------------------------------------- análisis
def cargar(path: Path = OUT) -> dict:
    with open(path) as f:
        rows = list(csv.DictReader(f))
    out = {}
    for k in rows[0]:
        if k.endswith("_res") or k in ("modo", "tipo"):
            out[k] = np.array([r[k] for r in rows])
        else:
            out[k] = np.array([float(r[k]) if r[k] not in ("", "nan") else np.nan for r in rows])
    return out


def resumen(c: dict, arm: str, sel: np.ndarray) -> dict:
    res, r, pct, mn = c[arm + "_res"][sel], c[arm + "_r"][sel], c[arm + "_pct"][sel], c[arm + "_min"][sel]
    plan = res != "nada"                                           # planes con instrucción de entrar
    tr = np.isin(res, ("obj1", "stop", "caduca"))
    np_ = max(int(plan.sum()), 1)
    rv = np.nan_to_num(r)
    ok = np.isin(res, ("obj1", "stop"))
    return {"origenes": int(sel.sum()), "planes": int(plan.sum()), "trades": int(tr.sum()),
            "no_entres_pct": round(100 * float(np.mean(~plan)), 1),
            "toca_obj1_pct": round(100 * float(np.sum(res == "obj1")) / np_, 1),
            "stop_pct": round(100 * float(np.sum(res == "stop")) / np_, 1),
            "caduca_pct": round(100 * float(np.sum(np.isin(res, ("caduca", "no_act")))) / np_, 1),
            "no_act_pct": round(100 * float(np.sum(res == "no_act")) / np_, 1),
            "exp_r_trade": round(float(np.nanmean(r[tr])), 4) if tr.any() else None,
            "exp_pct_trade": round(float(np.nanmean(pct[tr])), 4) if tr.any() else None,
            "r_origen": round(float(rv.mean()), 4), "pct_origen": round(float(np.nan_to_num(pct).mean()), 5),
            "min_mediana": round(float(np.median(mn[ok])), 1) if ok.any() else None}


def boot(c: dict, a: str, b: str, sel: np.ndarray, campo: str = "r", por: str = "origen", n_boot: int = 2000, seed: int = 0) -> list:
    """IC95 de (b - a) por bootstrap de bloques de 1 día. por='origen' (sin operación = 0) o 'trade' (media por operación)."""
    day = (c["t"][sel] // 86_400_000).astype(np.int64)
    u, inv = np.unique(day, return_inverse=True)
    out = []
    for arm in (a, b):
        v = c[f"{arm}_{campo}"][sel]
        tr = ~np.isnan(v) if por == "trade" else np.ones(len(v), bool)
        out.append((np.bincount(inv, np.where(tr, np.nan_to_num(v), 0.0), len(u)), np.bincount(inv, tr.astype(float), len(u))))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(u), (n_boot, len(u)))
    m = [s[idx].sum(1) / np.maximum(k[idx].sum(1), 1) for s, k in out]
    dif = m[1] - m[0]
    pt = out[1][0].sum() / out[1][1].sum() - out[0][0].sum() / out[0][1].sum()
    return [round(float(pt), 4), round(float(np.percentile(dif, 2.5)), 4), round(float(np.percentile(dif, 97.5)), 4)]


def informe(corte: str = "2026-06-01") -> dict:
    c = cargar()
    T = int(np.datetime64(corte, "ms").astype(np.int64))
    tr, te = c["t"] < T, c["t"] >= T
    best, bv = None, -9.0
    print("== train: rejilla scalping (obedece NO ENTRES)")
    for k in COMBOS:
        s = resumen(c, _nombre(k), tr)
        print(_nombre(k), s)
        if s["trades"] >= 2000 and s["exp_r_trade"] is not None and s["exp_r_trade"] > bv:
            best, bv = _nombre(k), s["exp_r_trade"]
    print("elegido (train, max exp R/trade con >= 2000 trades):", best)
    out = {"elegido": best}
    for per, sel in (("train", tr), ("test", te)):
        print(f"== {per}")
        for arm in ("h240", "h240ob", "h30", "h30ob", best, best + "all"):
            out[(per, arm)] = resumen(c, arm, sel)
            print(f"{arm:16s}", out[(per, arm)])
        for ref in ("h240ob", "h30ob"):
            for campo, por in (("r", "origen"), ("r", "trade"), ("pct", "origen"), ("pct", "trade")):
                ic = boot(c, ref, best, sel, campo, por)
                out[(per, ref, campo, por)] = ic
                print(f"  {best} - {ref} [{campo}/{por}]: {ic}")
    return out
