"""Simulación de la guarda de impulso de analizar.py sobre klines 1m reales (docs/research/guarda_impulso.md).

Por cada origen (cada `paso` min) reconstruye con datos causales lo que el motor da a analizar():
  sesgo = bias.score_series (1h cerradas, real); flujo = orderflow.compute_tf 1m/5m/15m con taker_buy de klines (sin footprint,
  ballenas, OI ni liquidaciones: no hay histórico gratis); zonas = micro_levels.compute_tf 1m/5m (sin absorción/liqs);
  ATR 5m como engine._atr5; sigma 60 min = primer_paso.sigma_horizonte. Sin nivel clave (contexto de niveles no reproducible aquí).
Guarda: rasgos de analizar.impulso y, por origen, el plan SIN guarda, el plan condicional que daría la guarda y el lado contrario,
resueltos con feedback.resolver_plan (stop primero si stop y objetivo caen en la misma vela; expira 4 h).
Uso: python3 -m btcintel.research.guarda_impulso 2025-01 2026-11 [paso_min] -> .cache/guarda_impulso.csv
"""
from __future__ import annotations

import csv
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from .. import analizar as az
from .. import bias
from .. import feedback as fb
from .. import micro_levels as ml
from .. import orderflow as of
from .. import primer_paso as pp
from ..backtest.data import load_klines
from ..bars import bars_to_arrays

OUT = Path(__file__).resolve().parents[2] / ".cache" / "guarda_impulso.csv"
COSTO_BPS = 10.0          # 2 x (fee 4 + slippage 1) bps, como engine.analizar
A: dict = {}
S: dict = {}


def _meses(a: str, b: str) -> list[str]:
    y, m = map(int, a.split("-"))
    out = []
    while f"{y:04d}-{m:02d}" <= b:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _agg_ok(a: dict, tf_min: int) -> dict:
    """reduceat sobre índices de inicio exige grupos contiguos; recorta a los grupos completos."""
    g = (a["t"] // (tf_min * 60_000)).astype(np.int64)
    cut = np.flatnonzero(np.diff(g)) + 1
    st = np.concatenate([[0], cut]).astype(int)
    en = np.concatenate([cut, [len(g)]]).astype(int)
    out = {"t": g[st] * tf_min * 60_000.0, "o": a["o"][st], "c": a["c"][en - 1]}
    for k, f in (("h", np.maximum), ("l", np.minimum), ("v", np.add), ("bv", np.add)):
        out[k] = f.reduceat(a[k], st)
    ok = (en - st) == tf_min
    return {k: v[ok] for k, v in out.items()}


def _init(meses: list[str]) -> None:
    bars = load_klines("BTCUSDT", "1m", meses)
    A.update(bars_to_arrays(bars))
    ah = _agg_ok(A, 60)
    S["th"] = ah["t"]
    S["score"] = bias.score_series(ah)["score"]


def _r(plan: dict, t0: int, n: int) -> tuple[float | None, str | None, int | None]:
    """R neto del plan (None = no se activó) con velas 1m reales posteriores."""
    j1 = min(len(A["t"]), n + 720)
    fut = {k: A[k][n - 1:j1] for k in ("t", "h", "l", "c")}
    res = fb.resolver_plan(plan["escenarios"], fut, t0, t0 + 12 * 3600_000)
    for e, r in zip(plan["escenarios"], res):
        if r and r.get("r_net") is not None:
            return float(r["r_net"]), r["resultado"], e["dir"]
    return None, None, None


def _r_fill(plan: dict, t0: int, n: int) -> tuple[float | None, str | None, int | None]:
    """Como _r pero el escenario condicional entra al CIERRE 1m que cruza el trigger (no al trigger): feedback.resolver_lado
    supone la entrada en el trigger, lo que regala (cierre - trigger) a favor. Stop/objetivos iguales; R neto recalculado."""
    j1 = min(len(A["t"]), n + 720)
    t, c = A["t"], A["c"]
    best = None
    for e in plan["escenarios"]:
        trig = e.get("trigger")
        if trig is None:
            return _r(plan, t0, n)
        d = e["dir"]
        lim = int(np.searchsorted(t, t0 + fb.EXPIRA_MS))
        hit = np.flatnonzero(d * (c[n + 1:lim] - trig) > 0)                   # misma 1a vela que resolver_lado
        if len(hit):
            j = n + 1 + int(hit[0])
            if best is None or j < best[0]:
                best = (j, e)
    if best is None:
        return None, None, None
    j, e = best
    d, ent = e["dir"], float(c[j])
    cost = ent * float(e.get("costo_pct", 0.1)) / 100
    risk = d * (ent - e["stop"])
    if risk <= 0:
        return -1.0, "stop", d
    if d * (e["tp1"] - ent) <= 0:
        ent = e["tp1"]                                                    # ya pasó obj. 1: cuenta como g1 sin recorrido extra
    rr = lambda tp: round((d * (tp - ent) - cost) / (risk + cost), 3)     # noqa: E731
    e2 = {**e, "entry": ent, "trigger": None, "tipo": "mercado", "rr1": rr(e["tp1"]), "rr2": rr(e["tp2"])}
    fut = {k: A[k][j:j1] for k in ("t", "h", "l", "c")}
    r = fb.resolver_lado(e2, fut, int(t[j]), int(t[j]) + 12 * 3600_000)
    return (float(r["r_net"]), r["resultado"], d) if r and r.get("r_net") is not None else (None, None, None)


def _origen(t0: int) -> dict | None:
    n = int(np.searchsorted(A["t"], t0))                   # velas cerradas: [:n] (apertura + 60 s <= t0)
    if n < 3600 or n + 720 > len(A["t"]) or A["t"][n - 1] != t0 - 60_000 or A["t"][n - 3600] != t0 - 3600 * 60_000:
        return None
    w = {k: v[n - 3600:n] for k, v in A.items()}
    px = float(w["c"][-1])
    k1h = int(np.searchsorted(S["th"] + 3600_000, t0, side="right")) - 1
    if k1h < 24 * 30:
        return None
    sesgo = {"score": float(S["score"][k1h]), "reasons": []}
    por_tf = {}
    for tf, m in (("1m", 1), ("5m", 5), ("15m", 15)):
        a = w if m == 1 else _agg_ok(w, m)
        a = {k: v[-240:] for k, v in a.items()}
        por_tf[tf] = of.compute_tf(a, now_ms=t0, tf_ms=m * 60_000, price=px)
    flujo = of.agregar(por_tf)
    w2 = {k: v[-2000:] for k, v in w.items()}
    micro = {tf: ml.compute_tf(tf, w2, t0) for tf in ("1m", "5m")}
    atr5 = ml._atr(ml._agg({k: v[-400:] for k, v in w.items()}, 5))
    atr5 = atr5 if atr5 == atr5 and atr5 > 0 else None
    sg = pp.sigma_horizonte({k: w[k][-3000:] for k in ("t", "h", "l", "c")}, 60)
    velas = {k: w[k][-1500:] for k in ("t", "o", "h", "l", "c")}
    kw = dict(micro=micro, atr5=atr5, costo_bps=COSTO_BPS, now_ms=t0, sigma_fn=lambda h: sg)
    p0 = az.analizar(px, sesgo, flujo, **kw)                                   # sin guarda (comportamiento previo)
    if not p0.get("disponible"):
        return None
    zonas = az._zonas(micro)
    imp = az.impulso(velas, px, sg, [z["desde"] for z in zonas], [z["hasta"] for z in zonas])
    if imp is None:
        return None
    row = {"t": t0, "px": px, "sc": p0["puntaje"], "d": p0["dir"], "modo": p0["modo"], "sg60": sg,
           "z30": imp["z"].get(30), "z60": imp["z"].get(60), "z90": imp["z"].get(90), "racha5": imp["racha5"],
           "ema5": imp["ema5"], "ema15": imp["ema15"], "roto_ab": imp["roto_abajo"] or "", "roto_ar": imp["roto_arriba"] or ""}
    r, k, dd = _r(p0, t0, n)
    row.update(tipo=p0["escenarios"][0]["tipo"], r0=r, k0=k, d0=dd)
    if p0["dir"]:
        g = az.guarda
        az.guarda = lambda imp_, d_: ["forzada"]                              # plan que daría la guarda (código real)
        try:
            pg = az.analizar(px, sesgo, flujo, velas=velas, **kw)
        finally:
            az.guarda = g
        r, k, dd = _r(pg, t0, n)
        row.update(rg=r, kg=k, dg=dd)
        r, k, dd = _r_fill(pg, t0, n)
        row.update(rgf=r, kgf=k)
        imps = az.impulso(velas, px, sg)                                      # roto solo con el piso/techo estructural previo
        row.update(roto_ab_s=imps["roto_abajo"] or "", roto_ar_s=imps["roto_arriba"] or "")
        inv = az.analizar(px, {"score": -sesgo["score"]}, {**flujo, "score": -flujo["score"]}, **kw)   # lado contrario
        r, k, dd = _r(inv, t0, n) if inv["dir"] == -p0["dir"] else (None, None, None)
        row.update(rf=r, kf=k, df=dd)
    return row


def _mes(args) -> list[dict]:
    mo, paso = args
    t0 = int(np.datetime64(mo + "-01", "ms").astype(np.int64))
    y, m = map(int, mo.split("-"))
    t1 = int(np.datetime64((f"{y + 1:04d}-01" if m == 12 else f"{y:04d}-{m + 1:02d}") + "-01", "ms").astype(np.int64))
    return [r for t in range(t0, t1, paso * 60_000) if (r := _origen(t))]


def main(a: str, b: str, paso: int = 30) -> None:
    y, m = map(int, a.split("-"))
    pre = f"{y - 1:04d}-{m + 10:02d}" if m <= 2 else f"{y:04d}-{m - 2:02d}"     # 2 meses de calentamiento (sesgo 1h >= 30 días)
    todos = _meses(pre, b)
    with Pool(4, initializer=_init, initargs=(todos,)) as pool:
        rows = [r for rr in pool.map(_mes, [(mo, paso) for mo in _meses(a, b)]) for r in rr]
    OUT.parent.mkdir(exist_ok=True)
    keys = sorted({k for r in rows for k in r})
    with open(OUT, "w", newline="") as f:
        wr = csv.DictWriter(f, keys)
        wr.writeheader()
        wr.writerows(rows)
    print(len(rows), "orígenes ->", OUT)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 30)


# ----------------------------------------------------------------------------- análisis del CSV
def cargar_csv(path: Path = OUT) -> dict:
    with open(path) as f:
        rows = list(csv.DictReader(f))
    num = lambda x: float(x) if x not in ("", None) else np.nan          # noqa: E731
    cols = {k: np.array([num(r[k]) for r in rows]) for k in ("t", "d", "z30", "z60", "z90", "racha5", "ema5", "ema15", "r0", "rg", "rf", "rgf")}
    cols["roto_ab"] = np.array([r["roto_ab"] != "" for r in rows])
    cols["roto_ar"] = np.array([r["roto_ar"] != "" for r in rows])
    cols["roto_ab_s"] = np.array([r.get("roto_ab_s", "") != "" for r in rows])
    cols["roto_ar_s"] = np.array([r.get("roto_ar_s", "") != "" for r in rows])
    cols["mercado"] = np.array([r["tipo"] == "mercado" for r in rows])
    cols["k0"] = np.array([r["k0"] for r in rows])
    cols["kg"] = np.array([r.get("kg", "") for r in rows])
    return cols


def zcontra(c: dict) -> np.ndarray:
    z = np.vstack([c["z30"], c["z60"], c["z90"]])
    return np.nanmax(-c["d"] * z, axis=0)


def dispara(c: dict, k: float, roto: bool, racha: int | None, ema: bool, solo_mercado: bool) -> np.ndarray:
    d = c["d"]
    f = zcontra(c) >= k
    if roto:
        f |= np.where(d > 0, c["roto_ab"], c["roto_ar"])
    if racha:
        f |= -d * c["racha5"] >= racha
    if ema:
        f |= (c["ema5"] == -d) & (c["ema15"] == -d)
    f &= d != 0
    if solo_mercado:
        f &= c["mercado"]
    return f


def _peor_racha(r: np.ndarray) -> int:
    best = cur = 0
    for x in r:
        cur = cur + 1 if x < 0 else 0
        best = max(best, cur)
    return best


def metricas(c: dict, f: np.ndarray, sel: np.ndarray, alt: str = "rg", k_evento: float = 2.0, n_boot: int = 3000, seed: int = 0) -> dict:
    """f: dispara; sel: orígenes del periodo. R por origen (sin trade = 0). Bootstrap por bloques de 1 día de la diferencia."""
    r0 = np.nan_to_num(c["r0"])
    ra = np.where(f, np.nan_to_num(c[alt]), r0)
    tr0 = ~np.isnan(c["r0"])
    tra = np.where(f, ~np.isnan(c[alt]), tr0)
    ev = (zcontra(c) >= k_evento) & (c["d"] != 0)
    out = {}
    for nm, r, tr, ff in (("sin", r0, tr0, np.zeros_like(f)), ("con", ra, tra, f)):
        s = sel & tr
        rr = r[s]
        out[nm] = {"n_trades": int(s.sum()), "exp_R_trade": round(float(rr.mean()), 4) if len(rr) else None,
                   "pct_stop": round(float(np.mean(rr <= -0.999)), 3) if len(rr) else None,
                   "peor_racha": _peor_racha(rr), "maxDD_R": round(float(np.max(np.maximum.accumulate(np.cumsum(rr)) - np.cumsum(rr))), 1) if len(rr) else None,
                   "R_por_origen": round(float(r[sel].mean()), 4),
                   "contra_impulso_k%g" % k_evento: int((ev & sel & ~ff & (c["d"] != 0)).sum())}
    dif = (ra - r0)[sel]
    day = (c["t"][sel] // 86_400_000).astype(np.int64)
    u, inv = np.unique(day, return_inverse=True)
    sums = np.bincount(inv, dif)
    cnt = np.bincount(inv)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(u), (n_boot, len(u)))
    bm = sums[idx].sum(1) / cnt[idx].sum(1)
    out["disparos"] = int((f & sel).sum())
    out["dif_R_origen"] = round(float(dif.mean()), 5)
    out["ic95_bloques"] = [round(float(np.percentile(bm, 2.5)), 5), round(float(np.percentile(bm, 97.5)), 5)]
    fs = f & sel
    out["en_disparos"] = {"R_sin": round(float(r0[fs].mean()), 4) if fs.any() else None,
                          "R_con": round(float(ra[fs].mean()), 4) if fs.any() else None}
    return out


def informe(corte: str = "2026-06-01", alt: str = "rgf") -> None:
    """Tabla de reglas candidatas: elegir con train (< corte) y confirmar en test (>= corte). alt: rgf (fill realista), rg, rf."""
    c = cargar_csv()
    T = int(np.datetime64(corte, "ms").astype(np.int64))
    zc, d = zcontra(c), c["d"]
    roto = np.where(d > 0, c["roto_ab"], c["roto_ar"])
    rs = np.where(d > 0, c["roto_ab_s"], c["roto_ar_s"])
    racha, ema = -d * c["racha5"], (c["ema5"] == -d) & (c["ema15"] == -d)
    reglas = {"z>=1.5": zc >= 1.5, "z>=2": zc >= 2, "z>=2.5": zc >= 2.5, "z>=3": zc >= 3,
              "z>=2|roto&z>=1": (zc >= 2) | (roto & (zc >= 1)), "z>=2|roto&z>=1.5": (zc >= 2) | (roto & (zc >= 1.5)),
              "z>=2|rotoS&z>=1": (zc >= 2) | (rs & (zc >= 1)), "z>=2|rotoS&z>=1.5": (zc >= 2) | (rs & (zc >= 1.5)),
              "z>=2|racha>=8": (zc >= 2) | (racha >= 8), "z>=2|ema&z>=1": (zc >= 2) | (ema & (zc >= 1)), "siempre": np.ones_like(zc, bool)}
    for per, sel in (("train", c["t"] < T), ("test", c["t"] >= T)):
        print(f"== {per} (n orígenes {int(sel.sum())}, alt={alt})")
        for nm, f in reglas.items():
            m = metricas(c, f & (d != 0), sel, alt=alt, n_boot=2000)
            s, w = m["sin"], m["con"]
            print(f"{nm:18s} disp {m['disparos']:5d} ({m['disparos'] / sel.sum():.1%}) dif/orig {m['dif_R_origen']:+.4f} ic95 {m['ic95_bloques']} "
                  f"R en disp {m['en_disparos']['R_sin']}->{m['en_disparos']['R_con']} | exp/trade {s['exp_R_trade']:+.4f}->{w['exp_R_trade']:+.4f} "
                  f"stop {s['pct_stop']}->{w['pct_stop']} racha {s['peor_racha']}->{w['peor_racha']} contra2σ {s['contra_impulso_k2']}->{w['contra_impulso_k2']}")
