"""Dirección a 1-15 min con fuentes de microestructura no probadas (pre-registro: docs/research/direccion_micro.md).

H1 libro (bookDepth), H2 basis (premiumIndex), H3 lead-lag spot->perp, H4 ETH->BTC, H5 tamaño de orden (aggTrades), H6 mezcla H1-H4.
Datos: scripts/descargar_micro.py -> data/hist/micro/; perps 1m de .cache/corto_*.npz (ml/corto.load_klines).
Uso: python3 -m btcintel.research.micro_bt --fase dev   |   --fase final  (final solo evalúa lo que pasó dev; holdout >= 2026-06-01)
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import time
from pathlib import Path

import numpy as np

from ..config import ROOT
from ..ml.train import auc, fit_logistic, predict_logistic
from . import harness

MIN = 60_000
DAY = 86_400_000
T0 = int(np.datetime64("2023-01-01", "ms").astype(np.int64))
HOLDOUT = int(np.datetime64("2026-06-01", "ms").astype(np.int64))
FIN = int(np.datetime64("2026-12-01", "ms").astype(np.int64))
HORIZONTES = (1, 5, 15)
HIPOTESIS = ("H1", "H2", "H3", "H4", "H5", "H6")
ALPHA = 0.05 / (len(HIPOTESIS) * len(HORIZONTES))
LAM, Q_UMBRAL, SP_MIN = 100.0, 95.0, 0.001
COST, COST_MAKER = harness.COST, harness.FEE_MAKER
OUT = ROOT / "data"


# ---------- utilidades causales ----------
def suma_win(x: np.ndarray, n: int) -> np.ndarray:
    """Suma de x[i-n+1..i]; NaN si la ventana tiene algún NaN o i < n-1."""
    f = np.where(np.isfinite(x), x, 0.0)
    bad = (~np.isfinite(x)).astype(np.int64)
    cs, cb = np.concatenate(([0.0], np.cumsum(f))), np.concatenate(([0], np.cumsum(bad)))
    out = np.full(len(x), np.nan)
    s, b = cs[n:] - cs[:-n], cb[n:] - cb[:-n]
    out[n - 1:] = np.where(b == 0, s, np.nan)
    return out


def lag(x: np.ndarray, k: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    out[k:] = x[:-k]
    return out


def lr(c: np.ndarray, k: int) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.log(c / lag(c, k))


def imb(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(a + b > 0, (a - b) / (a + b), np.nan)


def alinear(t_grid: np.ndarray, t_src: np.ndarray, x: np.ndarray) -> np.ndarray:
    """x en la rejilla t_grid por coincidencia exacta de t (apertura de minuto); NaN si falta."""
    o = np.argsort(t_src, kind="stable")
    ts, xs = t_src[o], x[o]
    k = np.clip(np.searchsorted(ts, t_grid), 0, max(len(ts) - 1, 0))
    out = np.full(len(t_grid), np.nan)
    if len(ts):
        ok = ts[k] == t_grid
        out[ok] = xs[k[ok]]
    return out


# ---------- datos ----------
def _desc():
    p = ROOT / "scripts" / "descargar_micro.py"
    spec = importlib.util.spec_from_file_location("descargar_micro", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def cargar(desde: int = T0 - 2 * DAY) -> dict[str, np.ndarray]:
    """Rejilla 1m del perp BTC (desde `desde` hasta FIN) con todas las fuentes alineadas (NaN donde falta)."""
    from ..ml.corto import load_klines
    b = load_klines("BTCUSDT")
    s = (b["t"] >= desde) & (b["t"] < FIN)
    a = {k: v[s] for k, v in b.items()}
    t = a["t"]
    e = load_klines("ETHUSDT")
    for k in ("c", "v", "bv"):
        a[f"eth_{k}"] = alinear(t, e["t"], e[k])
    d = _desc()
    ms = d.meses("2022-12", "2026-11")
    for fuente, cols in (("premium", ("c",)), ("index", ("c",)), ("spot", ("c", "v", "bv")),
                         ("bookdepth", ("n_m1", "n_m2", "n_m5", "n_p1", "n_p2", "n_p5")),
                         ("aggsize", ("bS", "sS", "bM", "sM", "bL", "sL"))):
        z = d.cargar(fuente, "BTCUSDT", ms)
        for c in cols:
            a[f"{fuente}_{c}"] = alinear(t, z["t"], z[c]) if z is not None else np.full(len(t), np.nan)
    return a


# ---------- rasgos ----------
def rasgos(a: dict[str, np.ndarray]) -> dict[str, tuple[list[str], np.ndarray]]:
    c = a["c"]
    r1 = lr(c, 1)
    F: dict[str, np.ndarray] = {}
    # H1 libro
    i1, i2, i5 = (imb(a[f"bookdepth_n_m{k}"], a[f"bookdepth_n_p{k}"]) for k in (1, 2, 5))
    F.update(bk_imb1=i1, bk_imb2=i2, bk_imb5=i5, bk_dimb1_5=i1 - lag(i1, 5), bk_dimb1_15=i1 - lag(i1, 15))
    # H2 basis
    p = a["premium_c"]
    m60, m1440 = suma_win(p, 60) / 60, suma_win(p, 1440) / 1440
    sd1440 = np.sqrt(np.maximum(suma_win(p * p, 1440) / 1440 - m1440 ** 2, 1e-18))
    F.update(pr_dev60=p - m60, pr_d1=p - lag(p, 1), pr_d5=p - lag(p, 5), pr_z1440=(p - m1440) / sd1440)
    # H3 spot -> perp
    sc, sv, sbv = a["spot_c"], a["spot_v"], a["spot_bv"]
    F.update(sp_r1=lr(sc, 1) - r1, sp_r5=lr(sc, 5) - lr(c, 5),
             sp_imb1=imb(sbv, sv - sbv), sp_imb5=imb(suma_win(sbv, 5), suma_win(sv - sbv, 5)))
    # H4 ETH -> BTC
    ec, ev, ebv = a["eth_c"], a["eth_v"], a["eth_bv"]
    imb_btc5 = imb(suma_win(a["bv"], 5), suma_win(a["v"] - a["bv"], 5))
    F.update(et_r1=lr(ec, 1) - r1, et_r5=lr(ec, 5) - lr(c, 5),
             et_imb5=imb(suma_win(ebv, 5), suma_win(ev - ebv, 5)) - imb_btc5)
    # H5 tamaño de orden
    bL, sL, bS, sS = a["aggsize_bL"], a["aggsize_sL"], a["aggsize_bS"], a["aggsize_sS"]
    tot15 = sum(suma_win(a[f"aggsize_{k}"], 15) for k in ("bS", "sS", "bM", "sM", "bL", "sL"))
    with np.errstate(divide="ignore", invalid="ignore"):
        net15 = np.where(tot15 > 0, (suma_win(bL, 15) - suma_win(sL, 15)) / tot15, np.nan)
    F.update(ag_L1=imb(bL, sL), ag_L5=imb(suma_win(bL, 5), suma_win(sL, 5)), ag_L15=imb(suma_win(bL, 15), suma_win(sL, 15)),
             ag_S5=imb(suma_win(bS, 5), suma_win(sS, 5)), ag_Lnet15=net15)
    # B0 referencia (ya probado)
    F.update(b0_r1=r1, b0_r5=lr(c, 5), b0_imb5=imb_btc5)
    grupos = {"H1": [k for k in F if k.startswith("bk_")], "H2": [k for k in F if k.startswith("pr_")],
              "H3": [k for k in F if k.startswith("sp_")], "H4": [k for k in F if k.startswith("et_")],
              "H5": [k for k in F if k.startswith("ag_")], "B0": [k for k in F if k.startswith("b0_")]}
    grupos["H6"] = grupos["H1"] + grupos["H2"] + grupos["H3"] + grupos["H4"]
    return {g: (ns, np.column_stack([F[n] for n in ns])) for g, ns in grupos.items()}


def sigma60(c: np.ndarray) -> np.ndarray:
    r = lr(c, 1)
    s1, s2 = suma_win(r, 60), suma_win(r * r, 60)
    return np.sqrt(np.maximum(s2 / 60 - (s1 / 60) ** 2, 0.0))


# ---------- operación (convenciones de harness.sim, vectorizado en minutos) ----------
def simular(a: dict[str, np.ndarray], idx: np.ndarray, h: int, sp: np.ndarray, cost: float = COST) -> dict[str, np.ndarray]:
    """Para orígenes idx (cierre del minuto i): entrada open[i+1]; stop = tp = sp (relativo); salida al primer toque en las velas
    i+1..i+h (stop gana si ambos en la misma vela) o close[i+h]. Devuelve R neto largo/corto, retorno a h, minuto de salida."""
    o, hi, lo, c = a["o"], a["h"], a["l"], a["c"]
    n = len(o)
    ok = idx + h < n
    idx = idx[ok]
    sp = sp[ok]
    W = idx[:, None] + 1 + np.arange(h)[None, :]
    f = o[idx + 1]
    H, L = hi[W], lo[W]
    ret = c[idx + h] / f - 1
    out = {"idx": idx, "ret": ret, "sp": sp}
    for nm, d in (("L", 1), ("S", -1)):
        stop, tp = f * (1 - d * sp), f * (1 + d * sp)
        hs = (L <= stop[:, None]) if d > 0 else (H >= stop[:, None])
        ht = (H >= tp[:, None]) if d > 0 else (L <= tp[:, None])
        i_s = np.where(hs.any(1), hs.argmax(1), 10**9)
        i_t = np.where(ht.any(1), ht.argmax(1), 10**9)
        g = np.where((i_s == 10**9) & (i_t == 10**9), d * ret, np.where(i_s <= i_t, -sp, sp))
        k = np.where((i_s == 10**9) & (i_t == 10**9), h - 1, np.minimum(i_s, i_t))
        out[f"g{nm}"] = g
        out[f"R{nm}"] = (g - 2 * cost) / sp
        out[f"Rm{nm}"] = (g - 2 * COST_MAKER) / sp
        out[f"k{nm}"] = k
    return out


# ---------- estadística ----------
def boot_dias(x: np.ndarray, dia: np.ndarray, B: int = 2000, seed: int = 7) -> np.ndarray:
    """Medias bootstrap remuestreando días completos (bloques de 1 día)."""
    u, inv = np.unique(dia, return_inverse=True)
    S, N = np.bincount(inv, weights=x, minlength=len(u)), np.bincount(inv, minlength=len(u)).astype(float)
    rng = np.random.default_rng(seed)
    out = np.empty(B)
    for j in range(0, B, 250):
        ii = rng.integers(0, len(u), (min(250, B - j), len(u)))
        out[j:j + len(ii)] = S[ii].sum(1) / np.maximum(N[ii].sum(1), 1)
    return out


def p_azar(r_real: np.ndarray, r_opp: np.ndarray, B: int = 5000, seed: int = 11) -> float:
    rng = np.random.default_rng(seed)
    m0, ge = r_real.mean(), 0
    for j in range(0, B, 250):
        pick = rng.random((min(250, B - j), len(r_real))) < 0.5
        ge += int(np.sum(np.where(pick, r_real, r_opp).mean(1) >= m0))
    return (ge + 1) / (B + 1)


def evaluar(tr: dict, brier: dict) -> dict:
    """tr: arrays de operaciones (R, Ropp, Rm, g, ret, d, dia); brier: p, y, base, dia de todos los orígenes elegibles."""
    n = len(tr["R"])
    res: dict = {"n": int(n)}
    if n >= 20:
        nz = tr["ret"] != 0
        hit = (np.sign(tr["ret"][nz]) == tr["d"][nz]).astype(float)
        bh = boot_dias(hit, tr["dia"][nz])
        bR = boot_dias(tr["R"], tr["dia"])
        mR = float(tr["R"].mean())
        res.update(precision=round(float(hit.mean()), 4), prec_ic95=[round(float(np.percentile(bh, 2.5)), 4),
                                                                      round(float(np.percentile(bh, 97.5)), 4)],
                   exp_r_neta=round(mR, 4), exp_r_ic95=[round(float(np.percentile(bR, 2.5)), 4), round(float(np.percentile(bR, 97.5)), 4)],
                   exp_pct_neta=round(float((tr["g"] - 2 * COST).mean()) * 100, 4), exp_pct_bruta=round(float(tr["g"].mean()) * 100, 4),
                   exp_r_maker=round(float(tr["Rm"].mean()), 4),
                   p_boot=round(float((np.sum(bR - mR >= mR) + 1) / (len(bR) + 1)), 5),
                   p_azar=round(p_azar(tr["R"], tr["Ropp"]), 5), dias=int(len(np.unique(tr["dia"]))))
    p, y, base = brier["p"], brier["y"], brier["base"]
    if len(p):
        bm, bb = (p - y) ** 2, (base - y) ** 2
        bd = boot_dias(bb - bm, brier["dia"])
        res.update(n_origenes=int(len(p)), brier=round(float(bm.mean()), 6), brier_base=round(float(bb.mean()), 6),
                   bss=round(float(1 - bm.mean() / bb.mean()), 6),
                   p_brier=round(float((np.sum(bd - bd.mean() >= (bb - bm).mean()) + 1) / (len(bd) + 1)), 5),
                   auc=round(auc(p, y.astype(int)) or float("nan"), 4))
    return res


def pasa(r: dict, alpha: float) -> bool:
    return bool(r.get("n", 0) >= 20 and r["exp_r_neta"] > 0 and r["p_boot"] < alpha and r["p_azar"] < alpha
                and r["prec_ic95"][0] > 0.5 and r.get("bss", -1) > 0)


# ---------- walk-forward ----------
def inicio_mes(t: np.ndarray) -> np.ndarray:
    return t.astype("datetime64[ms]").astype("datetime64[M]").astype("datetime64[ms]").astype(np.int64)


def _ajustar(X, y):
    mu, sd = X.mean(0), X.std(0)
    sd = np.where(sd > 1e-12, sd, 1.0)
    Z = np.clip((X - mu) / sd, -5, 5)
    m = fit_logistic(Z, y, LAM)
    m["pre"] = (mu, sd)
    return m


def _pred(m, X):
    mu, sd = m["pre"]
    return predict_logistic(m, np.clip((X - mu) / sd, -5, 5))


def correr(a: dict, X: np.ndarray, h: int, fase: str, min_meses: int = 6) -> tuple[dict, dict]:
    """Devuelve (operaciones, brier) OOS concatenados. dev: meses de test en [inicio+min_meses, HOLDOUT); final: holdout entero."""
    t = a["t"]
    orig = np.flatnonzero(((t // MIN) % 5 == 4) & (t >= T0))
    orig = orig[orig + h + 1 < len(t)]
    sig = sigma60(a["c"])
    ok = np.isfinite(X[orig]).all(1) & np.isfinite(sig[orig]) & (sig[orig] > 0)
    orig = orig[ok]
    sim = simular(a, orig, h, np.maximum(sig[orig] * np.sqrt(h), SP_MIN))
    orig = sim["idx"]
    to, Xo, y = t[orig], X[orig], (sim["ret"] > 0).astype(float)
    fin_t = to + (h + 1) * MIN
    mo = inicio_mes(to)
    meses = np.unique(mo)
    if fase == "dev":
        mi = mo.astype("datetime64[ms]").astype("datetime64[M]").astype(np.int64)
        mi0 = int(mi.min()) if len(mi) else 0
        bloques = [(m, mo == m) for m in meses if m < HOLDOUT
                   and int(np.datetime64(int(m), "ms").astype("datetime64[M]").astype(np.int64)) - mi0 >= min_meses]
    else:
        bloques = [(HOLDOUT, (to >= HOLDOUT) & (to < FIN))]
    T = {k: [] for k in ("R", "Ropp", "Rm", "g", "ret", "d", "dia")}
    Bz = {k: [] for k in ("p", "y", "base", "dia")}
    for m0, sel_te in bloques:
        tr_ = (fin_t < m0 - DAY)
        if tr_.sum() < 1000 or sel_te.sum() == 0:
            continue
        mdl = _ajustar(Xo[tr_], y[tr_])
        p_tr = _pred(mdl, Xo[tr_])
        thr = np.percentile(np.abs(p_tr - 0.5), Q_UMBRAL)
        base = float(y[tr_].mean())
        ii = np.flatnonzero(sel_te)
        p = _pred(mdl, Xo[ii])
        Bz["p"].append(p); Bz["y"].append(y[ii]); Bz["base"].append(np.full(len(ii), base)); Bz["dia"].append(to[ii] // DAY)
        busy = -1
        for j, pj in zip(ii, p):
            if abs(pj - 0.5) < thr or to[j] <= busy:
                continue
            d = 1 if pj > 0.5 else -1
            s, o_ = ("L", "S") if d > 0 else ("S", "L")
            T["R"].append(sim[f"R{s}"][j]); T["Ropp"].append(sim[f"R{o_}"][j]); T["Rm"].append(sim[f"Rm{s}"][j])
            T["g"].append(sim[f"g{s}"][j]); T["ret"].append(sim["ret"][j]); T["d"].append(d); T["dia"].append(to[j] // DAY)
            busy = to[j] + (int(sim[f"k{s}"][j]) + 1) * MIN
    T = {k: np.array(v, dtype=float) for k, v in T.items()}
    Bz = {k: (np.concatenate(v) if v else np.zeros(0)) for k, v in Bz.items()}
    return T, Bz


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fase", choices=("dev", "final"), default="dev")
    ap.add_argument("--hip", nargs="*", default=list(HIPOTESIS) + ["B0"])
    args = ap.parse_args(argv)
    t0 = time.time()
    a = cargar()
    G = rasgos(a)
    res: dict = {"fase": args.fase, "alpha": ALPHA, "resultados": {}}
    previo = OUT / "micro_dev.json"
    if args.fase == "dev" and previo.exists():   # corridas parciales (p.ej. H5 cuando termina su descarga) se fusionan
        res["resultados"] = json.loads(previo.read_text()).get("resultados", {})
    if args.fase == "final":
        dev = json.loads((OUT / "micro_dev.json").read_text())
        llevar = [k for k, v in dev["resultados"].items() if v.get("pasa_dev")]
        res["llevadas"] = llevar
        res["alpha_final"] = 0.05 / len(llevar) if llevar else None
        if not llevar:
            print("Ninguna hipótesis pasó desarrollo: el holdout NO se abre.")
            (OUT / "micro_final.json").write_text(json.dumps(res, indent=1))
            return res
        claves = llevar
    else:
        claves = [f"{g}_h{h}" for g in args.hip for h in HORIZONTES]
    for k in claves:
        g, h = k.split("_h")
        h = int(h)
        T, Bz = correr(a, G[g][1], h, args.fase, min_meses=3 if g == "H5" else 6)
        r = evaluar(T, Bz)
        r["rasgos"] = G[g][0]
        if args.fase == "dev":
            r["pasa_dev"] = g != "B0" and pasa(r, ALPHA)
        else:
            r["pasa_final"] = pasa(r, res["alpha_final"])
        res["resultados"][k] = r
        print(k, {x: r.get(x) for x in ("n", "precision", "prec_ic95", "exp_r_neta", "exp_pct_bruta", "exp_r_maker", "p_boot",
                                        "p_azar", "bss", "auc", "pasa_dev", "pasa_final") if x in r}, flush=True)
    res["segundos"] = round(time.time() - t0, 1)
    (OUT / f"micro_{args.fase}.json").write_text(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    main()
