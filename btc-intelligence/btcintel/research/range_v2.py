"""Rango v2: candidatas de mejora a rangecast (pre-registro y resultados en docs/research/rango_v2.md).

Uso:
  python3 -m btcintel.research.range_v2 --fase dev                       # todas las candidatas, solo t < 2025-12-01
  python3 -m btcintel.research.range_v2 --fase final --cands C3 C9=C3+C6  # prueba final (12 meses) de las que pasen
Todo causal; solo numpy. Compara cada candidata con C0 (rangecast vigente) sobre los mismos orígenes.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

from .. import rangecast as rc
from .. import volmodel as vm
from ..config import ROOT

HOLD_T = 1_764_547_200_000          # 2025-12-01 00:00 UTC: inicio de la prueba final
DAY = 86_400_000
HOUR = 3_600_000
START_DAYS, REFIT_DAYS = 540, 90
BLOCK_BOOT, N_BOOT, SEED = 10, 2000, 7
N_CANDS = 9
ALPHA = 0.05 / N_CANDS
COV_LO, COV_HI = 0.78, 0.82
EXT_TOL = 0.5                       # % de empeoramiento máximo del pinball de máx/mín
WARM = 8640                         # 30 días de bloques (régimen C4)
QE = np.array(rc.QS)
QCv = np.array(rc.QC)

CANDS = {"C0": ([], None), "C1": (["ext"], None), "C2": (["season"], None), "C3": (["park"], None),
         "C4": ([], "vol"), "C5": (["pos"], None), "C6": (["lev"], None), "C7": ([], "trend"), "C8": (["cross"], None)}


# ---------------------------------------------------------------- datos
def load(sym: str) -> dict:
    z = np.load(ROOT / "data" / "hist" / f"levels_bt_{sym}.npz")
    return {"t": z["t"].astype(np.int64), "h": z["h"], "l": z["l"], "c": z["c"]}


def build(bars: dict) -> dict:
    """Bloques de 5m de rangecast + varianza de Parkinson realizada por bloque."""
    blk = rc.blocks(bars)
    bid = bars["t"] // vm.BLOCK_MS
    _, start, cnt = np.unique(bid, return_index=True, return_counts=True)
    idx = start[cnt == vm.BLOCK][:, None] + np.arange(vm.BLOCK)[None, :]
    lp = np.log(np.maximum(bars["h"], bars["l"]) / bars["l"]) ** 2 / (4 * math.log(2))
    blk["rp"] = lp[idx].sum(1)
    blk["t"] = blk["t"].astype(np.int64)
    return blk


def lmean(x, w):
    return np.log(np.maximum(vm.rolling_mean(x, w), vm.EPS))


def _asof(ts, vals, q, max_age=DAY):
    ts = np.asarray(ts, np.int64)
    o = np.argsort(ts, kind="stable")
    ts, vals = ts[o], np.asarray(vals, float)[o]
    i = np.searchsorted(ts, q, "right") - 1
    v = np.where(i >= 0, vals[np.maximum(i, 0)], np.nan)
    age = q - ts[np.maximum(i, 0)]
    return np.where((i >= 0) & (age <= max_age), v, np.nan)


def static_feats(blk: dict, sym: str, other: dict | None) -> dict:
    """Rasgos extra por bloque (todas filas usan solo información <= cierre del bloque)."""
    rv, c, t = blk["rv"], blk["c"], blk["t"]
    f = {"ext": np.column_stack([lmean(rv, 1), lmean(rv, 48), lmean(rv, 2016)]),
         "park": np.column_stack([lmean(blk["rp"], w) for w in vm.WINDOWS])}
    m288 = vm.rolling_mean(rv, 288)
    lev = []
    for w in (12, 288):
        r = np.full(len(c), np.nan)
        r[w:] = np.log(c[w:] / c[:-w])
        z = r / np.sqrt(np.maximum(m288 * w, vm.EPS))
        lev += [np.minimum(z, 0), np.maximum(z, 0)]
        if w == 288:
            f["_z24"] = z
    f["lev"] = np.column_stack(lev)
    f["_lvol30"] = lmean(rv, WARM)
    pdir = ROOT / "data" / "hist" / "posicionamiento"
    try:
        mz, fz = np.load(pdir / f"{sym}_metrics.npz"), np.load(pdir / f"{sym}_funding.npz")
        lo = np.log(np.where(mz["oi"] > 0, mz["oi"], np.nan))          # OI <= 0 = dato faltante (glitch)
        oi0, oi1, oi24 = (_asof(mz["t"], lo, t - k) for k in (0, HOUR, 24 * HOUR))
        fr = _asof(fz["t"], fz["rate"], t + vm.BLOCK_MS, 9 * HOUR)
        f["pos"] = np.column_stack([np.log(1e-6 + np.abs(fr)), np.abs(oi0 - oi1), np.abs(oi0 - oi24),
                                    np.abs(np.log(_asof(mz["t"], np.where(mz["taker"] > 0, mz["taker"], np.nan), t))),
                                    np.log(_asof(mz["t"], np.where(mz["acct_ls"] > 0, mz["acct_ls"], np.nan), t))])
    except FileNotFoundError:
        f["pos"] = np.full((len(t), 5), np.nan)
    if other is not None:
        j = np.searchsorted(other["t"], t)
        j = np.minimum(j, len(other["t"]) - 1)
        hit = other["t"][j] == t
        oc = np.column_stack([lmean(other["rv"], 12), lmean(other["rv"], 288)])[j]
        oc[~hit] = np.nan
        f["cross"] = oc
    return f


def season_feats(blk: dict, t_end: int, h: int) -> np.ndarray:
    """Perfil hora-de-semana de la RV estimado con bloques < t_end; log factor medio futuro (h) y última hora."""
    how = ((blk["t"] // HOUR) % 168).astype(int)
    tr = blk["t"] < t_end
    s = np.bincount(how[tr], blk["rv"][tr], 168) / np.maximum(np.bincount(how[tr], minlength=168), 1)
    s = s / max(blk["rv"][tr].mean(), vm.EPS)
    sb = np.maximum(s[how], 1e-6)
    fut = np.log(np.maximum(vm.fut_mean(sb, h), 1e-9))
    past = np.log(vm.rolling_mean(sb, 12))
    return np.column_stack([fut, past])


# ---------------------------------------------------------------- ajuste
def _tables(sig, U, D, R, bins, nb):
    out = []
    for b in range(nb):
        m = bins == b
        if m.sum() < 50:
            m = np.ones(len(bins), bool)
        out.append((np.quantile(R[m] / sig[m], QCv), np.quantile(U[m] / sig[m], QE), np.quantile(D[m] / sig[m], QE)))
    return out


def _cond(kind, F, o, sf):
    if kind == "vol":
        return np.log(F) - sf["_lvol30"][o]
    return sf["_z24"][o]


def fit_fold(X, ds, tr_all, h, cond, sf):
    """rc.fit generalizado: OLS log-RV (75 %), tablas de cuantiles normalizados (25 % final), opcional por tercil."""
    n = len(tr_all)
    nc = int(n * 0.25)
    gap = max(1, int(np.ceil(h / rc.STEP)))
    tr, cal = tr_all[: n - nc - gap], tr_all[n - nc:]
    mu = np.nanmean(X[tr], 0)
    mu = np.where(np.isfinite(mu), mu, 0.0)
    m = vm.fit_har(np.where(np.isfinite(X[tr]), X[tr], mu), ds["y"][tr])
    m["mu"] = mu
    F = vm.har_pred(np.where(np.isfinite(X[cal]), X[cal], mu), m)
    sig = np.sqrt(F * h)
    if cond:
        v = _cond(cond, F, ds["o"][cal], sf)
        m["edges"] = np.quantile(v, [1 / 3, 2 / 3])
        bins = np.searchsorted(m["edges"], v)
    else:
        bins = np.zeros(len(cal), int)
    m["tab"] = _tables(sig, ds["U"][cal], ds["D"][cal], ds["R"][cal], bins, 3 if cond else 1)
    return m


def predict_fold(m, X, ds, te, h, cond, sf):
    F = vm.har_pred(np.where(np.isfinite(X[te]), X[te], m["mu"]), m)
    sig = np.sqrt(F * h)
    bins = np.searchsorted(m["edges"], _cond(cond, F, ds["o"][te], sf)) if cond else np.zeros(len(te), int)
    qc = np.stack([m["tab"][b][0] for b in bins]) * sig[:, None]
    qu = np.stack([m["tab"][b][1] for b in bins]) * sig[:, None]
    qd = np.stack([m["tab"][b][2] for b in bins]) * sig[:, None]
    return qc, qu, qd


def pin(y, q, qs):
    d = y[:, None] - q
    return np.maximum(qs * d, (qs - 1) * d).mean(1)


# ---------------------------------------------------------------- walk-forward
def run_symbol(blk, sf, cands: dict, fase: str) -> dict:
    """Por horizonte: pérdidas por origen de cada candidata (mismos orígenes)."""
    out = {}
    for hn, h in rc.HORIZONS.items():
        ds = rc.dataset(blk, h)
        o = ds["o"]
        ok = (o >= WARM) & np.isfinite(ds["X"]).all(1) & np.isfinite(ds["y"]) & np.isfinite(sf["ext"][o]).all(1) \
            & np.isfinite(sf["_lvol30"][o]) & np.isfinite(sf["_z24"][o])
        sel = np.where(ok)[0]
        ds = {k: (v[sel] if isinstance(v, np.ndarray) else v) for k, v in ds.items()}
        o, to = ds["o"], blk["t"][ds["o"]]
        bounds = list(range(int(to[0] + START_DAYS * DAY), int(to[-1]) + 1, REFIT_DAYS * DAY))
        bounds = sorted(set([b for b in bounds if b != HOLD_T] + [HOLD_T]))
        emb = (int(np.ceil(h / rc.STEP)) + 1) * HOUR + DAY
        rec = {k: {"pc": [], "pe": [], "c80": [], "c50": [], "cu": [], "cd": [], "w": []} for k in cands}
        idx = []
        for i, b0 in enumerate(bounds):
            b1 = bounds[i + 1] if i + 1 < len(bounds) else int(to[-1]) + 1
            if fase == "dev" and b0 >= HOLD_T:
                break
            if fase == "final" and b0 < HOLD_T:
                continue
            te = np.where((to >= b0) & (to < b1))[0]
            tr = np.where(to <= b0 - emb)[0]
            if len(te) == 0 or len(tr) < rc.MIN_FIT:
                continue
            idx.append(te)
            for name, (feats, cond) in cands.items():
                cols = [ds["X"]]
                for fk in feats:
                    cols.append(season_feats(blk, int(to[tr[-1]]) + vm.BLOCK_MS, h)[o] if fk == "season" else sf[fk][o])
                X = np.column_stack(cols)
                m = fit_fold(X, ds, tr, h, cond, sf)
                qc, qu, qd = predict_fold(m, X, ds, te, h, cond, sf)
                R, U, D = ds["R"][te], ds["U"][te], ds["D"][te]
                r = rec[name]
                r["pc"].append(pin(R, qc, QCv))
                r["pe"].append(0.5 * (pin(U, qu, QE) + pin(D, qd, QE)))
                r["c80"].append((R >= qc[:, 0]) & (R <= qc[:, 4]))
                r["c50"].append((R >= qc[:, 1]) & (R <= qc[:, 3]))
                r["cu"].append((U >= qu[:, 0]) & (U <= qu[:, 2]))
                r["cd"].append((D >= qd[:, 0]) & (D <= qd[:, 2]))
                r["w"].append(100 * (qc[:, 4] - qc[:, 0]))
        idx = np.concatenate(idx)
        out[hn] = {"day": to[idx] // DAY, "hour": ((to[idx] // HOUR) % 24).astype(int), "year": (to[idx] // 31_556_952_000 + 1970).astype(int),
                   **{k: {kk: np.concatenate(vv).astype(float) for kk, vv in r.items()} for k, r in rec.items()}}
    return out


def boot(res: dict, cand: str, rng) -> dict:
    """Δ = 1 - media_h(Σ pinball cand / Σ pinball C0), bootstrap por bloques de días."""
    days = np.unique(np.concatenate([v["day"] for v in res.values()]))
    nd = len(days)
    L0, L1 = np.zeros((nd, len(res))), np.zeros((nd, len(res)))
    for j, v in enumerate(res.values()):
        di = np.searchsorted(days, v["day"])
        L0[:, j] = np.bincount(di, v["C0"]["pc"], nd)
        L1[:, j] = np.bincount(di, v[cand]["pc"], nd)
    delta = 1 - np.mean(L1.sum(0) / L0.sum(0))
    nb = int(np.ceil(nd / BLOCK_BOOT))
    st = rng.integers(0, nd - BLOCK_BOOT + 1, (N_BOOT, nb))
    ii = (st[:, :, None] + np.arange(BLOCK_BOOT)).reshape(N_BOOT, -1)[:, :nd]
    d_star = 1 - np.mean(L1[ii].sum(1) / L0[ii].sum(1), axis=1)
    p = float(np.mean(d_star - delta >= delta))
    return {"delta_pct": 100 * float(delta), "p": p, "ic90_pct": [100 * float(np.quantile(d_star, 0.05)), 100 * float(np.quantile(d_star, 0.95))]}


def summarize(res: dict, cand: str) -> dict:
    hz = {}
    for hn, v in res.items():
        c, b = v[cand], v["C0"]
        hz[hn] = {"n": int(len(c["pc"])), "pin_cierre_rel": float(c["pc"].sum() / b["pc"].sum()),
                  "pin_ext_rel": float(c["pe"].sum() / b["pe"].sum()), "cob80": float(c["c80"].mean()),
                  "cob50": float(c["c50"].mean()), "cob_max": float(c["cu"].mean()), "cob_min": float(c["cd"].mean()),
                  "ancho80_pct": float(c["w"].mean()),
                  "cob80_ano": {int(y): round(float(c["c80"][v["year"] == y].mean()), 3) for y in np.unique(v["year"])}}
    ext = 100 * (np.mean([x["pin_ext_rel"] for x in hz.values()]) - 1)
    return {"horizontes": hz, "ext_empeora_pct": float(ext)}


def cond_cov(res: dict, cand: str, hz=("5m", "15m", "1h")) -> dict:
    """Diagnóstico: cobertura 10-90 del cierre por tercil de la sigma propia (ancho ∝ sigma) y por hora UTC del origen."""
    out = {}
    for hn in hz:
        v = res[hn]
        c, w = v[cand]["c80"], v[cand]["w"]
        tb = np.searchsorted(np.quantile(w, [1 / 3, 2 / 3]), w)
        hr = [float(c[v["hour"] == k].mean()) for k in range(24)]
        out[hn] = {"tercil_sigma": [round(float(c[tb == k].mean()), 3) for k in range(3)],
                   "hora": [round(x, 3) for x in hr], "hora_min": [int(np.argmin(hr)), round(min(hr), 3)],
                   "hora_max": [int(np.argmax(hr)), round(max(hr), 3)], "n_por_hora": int(len(c) // 24),
                   "fuera_075_085": [f"h{k}:{x:.3f}" for k, x in enumerate(hr) if not 0.75 <= x <= 0.85]
                   + [f"t{k}:{x:.3f}" for k, x in enumerate(c[tb == k].mean() for k in range(3)) if not 0.75 <= x <= 0.85]}
    return out


def parse_cands(spec: list[str]) -> dict:
    out = {"C0": CANDS["C0"]}
    for s in spec:
        if "=" in s:
            name, parts = s.split("=")
            feats, cond = [], None
            for p in parts.split("+"):
                feats += CANDS[p][0]
                cond = cond or CANDS[p][1]
            out[name] = (sorted(set(feats)), cond)
        else:
            out[s] = CANDS[s]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="btcintel.research.range_v2")
    ap.add_argument("--fase", choices=["dev", "final"], default="dev")
    ap.add_argument("--cands", nargs="*", default=[k for k in CANDS if k != "C0"])
    ap.add_argument("--symbols", nargs="*", default=["BTCUSDT", "ETHUSDT"])
    ap.add_argument("--alpha", type=float, default=ALPHA)
    a = ap.parse_args(argv)
    cands = parse_cands(a.cands)
    blks = {s: build(load(s)) for s in a.symbols}
    rng = np.random.default_rng(SEED)
    rep = {"fase": a.fase, "alpha": a.alpha, "cands": {k: [v[0], v[1]] for k, v in cands.items()}, "simbolos": {}}
    for s in a.symbols:
        other = next((blks[x] for x in blks if x != s), None)
        sf = static_feats(blks[s], s, other)
        res = run_symbol(blks[s], sf, cands, a.fase)
        rep["simbolos"][s] = {k: {**summarize(res, k), **(boot(res, k, rng) if k != "C0" else {}), "cond": cond_cov(res, k)} for k in cands}
    print(f"fase={a.fase} alpha={a.alpha:.4f}")
    for k in cands:
        row = []
        for s in a.symbols:
            r = rep["simbolos"][s][k]
            cov = [v["cob80"] for v in r["horizontes"].values()]
            w = np.mean([v["ancho80_pct"] for v in r["horizontes"].values()])
            row.append(f"{s[:3]} Δ={r.get('delta_pct', 0):+.2f}% p={r.get('p', float('nan')):.4f} ext={r['ext_empeora_pct']:+.2f}% "
                       f"cob80 {min(cov):.3f}-{max(cov):.3f} ancho={w:.3f}%")
        bt, et = rep["simbolos"][a.symbols[0]][k], rep["simbolos"][a.symbols[-1]][k]
        ok = k != "C0" and bt["delta_pct"] > 0 and bt["p"] < a.alpha and et["delta_pct"] > 0 and max(bt["ext_empeora_pct"], et["ext_empeora_pct"]) <= EXT_TOL \
            and all(COV_LO <= v["cob80"] <= COV_HI for s in a.symbols for v in rep["simbolos"][s][k]["horizontes"].values())
        rep.setdefault("pasa", {})[k] = bool(ok)
        print(f"{k} {'PASA' if ok else '-'} | " + " | ".join(row))
    p = ROOT / "data" / f"range_v2_{a.fase}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rep, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
