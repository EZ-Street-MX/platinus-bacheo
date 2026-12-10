"""Rango v3-RV0: C0 (rangecast.fit vigente) vs CL (HAR sin filas RV=0). Pre-registro y resultados en docs/research/rango_v3_rv0.md.

Uso: python3 -m btcintel.research.range_v3_rv0 [--symbols BTCUSDT ETHUSDT]   → data/range_v3_rv0.json
Reutiliza el walk-forward de range_v2 (mismos orígenes, embargo, bootstrap por bloques de días). Solo numpy.
"""
from __future__ import annotations

import argparse
import json

import numpy as np

from .. import rangecast as rc
from .. import volmodel as vm
from ..config import ROOT
from . import range_v2 as r2
from .range_bt import DIST_K, reliability

LO = float(np.log(1e-12))
P_MEJORA = 0.05 / 6
P_PEOR, TOL_PEOR = 0.05, -0.5
TOL_COV, TOL_ECE, TOL_W, TOL_COND = 0.005, 0.005, 0.01, 0.005
MODELS = ("C0", "CL")


def limpio(X: np.ndarray, y: np.ndarray) -> np.ndarray:
    """= primer_paso_bt.limpio: filas sin RV ≤ 1e-12 en y ni en las features log."""
    return np.isfinite(y) & (y > 1e-12) & np.isfinite(X).all(1) & (X[:, 1:] > LO).all(1)


def fit_m(ds: dict, tr_all: np.ndarray, h: int, clean: bool) -> dict:
    """Réplica exacta de rc.fit (clean=False) o con OLS sin filas RV=0 (clean=True). sigma_unc común a ambos."""
    n = len(tr_all)
    nc = int(n * 0.25)
    gap = max(1, int(np.ceil(h / rc.STEP)))
    tr, cal = tr_all[: n - nc - gap], tr_all[n - nc:]
    reg = tr[limpio(ds["X"][tr], ds["y"][tr])] if clean else tr
    m = vm.fit_har(ds["X"][reg], ds["y"][reg])
    sig = np.sqrt(vm.har_pred(ds["X"][cal], m) * h)
    m.update(rc._dist(ds["U"][cal], ds["D"][cal], sig, ds["R"][cal]))
    m["sigma_unc"] = float(np.sqrt(np.mean(ds["y"][tr]) * h))
    return m


def run_symbol(blk: dict, final_only: bool = False) -> dict:
    out = {}
    for hn, h in rc.HORIZONS.items():
        ds = rc.dataset(blk, h)
        ok = np.isfinite(ds["X"]).all(1) & np.isfinite(ds["y"]) & np.isfinite(ds["base"]) & (ds["base"] > 0)
        sel = np.where(ok)[0]
        ds = {k: (v[sel] if isinstance(v, np.ndarray) else v) for k, v in ds.items()}
        to = blk["t"][ds["o"]]
        xbad = ~(ds["X"][:, 1:] > LO).all(1)
        bounds = list(range(int(to[0] + r2.START_DAYS * r2.DAY), int(to[-1]) + 1, r2.REFIT_DAYS * r2.DAY))
        bounds = sorted(set([b for b in bounds if b != r2.HOLD_T] + [r2.HOLD_T]))
        emb = (int(np.ceil(h / rc.STEP)) + 1) * r2.HOUR + r2.DAY
        rec = {k: {kk: [] for kk in ("pc", "pe", "br", "p", "ev", "c80", "cu", "cd", "w")} for k in MODELS}
        idx, n_xbad, smear = [], 0, {k: [] for k in MODELS}
        for i, b0 in enumerate(bounds):
            b1 = bounds[i + 1] if i + 1 < len(bounds) else int(to[-1]) + 1
            if final_only and b0 < r2.HOLD_T:
                continue
            te = np.where((to >= b0) & (to < b1))[0]
            n_xbad += int(xbad[te].sum())
            te = te[~xbad[te]]
            tr = np.where(to <= b0 - emb)[0]
            if len(te) == 0 or len(tr) < rc.MIN_FIT:
                continue
            idx.append(te)
            R, U, D = ds["R"][te], ds["U"][te], ds["D"][te]
            ms = {k: fit_m(ds, tr, h, k == "CL") for k in MODELS}
            L = np.array(DIST_K) * ms["C0"]["sigma_unc"]                 # mismos niveles para ambos
            ev = np.concatenate([U[:, None] >= L, D[:, None] >= L], 1).astype(float)
            for k, m in ms.items():
                smear[k].append(m["smear"])
                sig = np.sqrt(vm.har_pred(ds["X"][te], m) * h)
                qc = np.outer(sig, m["qc"])
                qu, qd = np.outer(sig, m["q"]["U"]), np.outer(sig, m["q"]["D"])
                p = np.concatenate([np.column_stack([rc.surv(m["surv"]["U"], x / sig) for x in L]),
                                    np.column_stack([rc.surv(m["surv"]["D"], x / sig) for x in L])], 1)
                r = rec[k]
                r["pc"].append(r2.pin(R, qc, r2.QCv))
                r["pe"].append(0.5 * (r2.pin(U, qu, r2.QE) + r2.pin(D, qd, r2.QE)))
                r["br"].append(((p - ev) ** 2).mean(1))
                r["p"].append(p.ravel()); r["ev"].append(ev.ravel())
                r["c80"].append((R >= qc[:, 0]) & (R <= qc[:, 4]))
                r["cu"].append((U >= qu[:, 0]) & (U <= qu[:, 2]))
                r["cd"].append((D >= qd[:, 0]) & (D <= qd[:, 2]))
                r["w"].append(100 * (qc[:, 4] - qc[:, 0]))
        idx = np.concatenate(idx)
        out[hn] = {"day": to[idx] // r2.DAY, "hour": ((to[idx] // r2.HOUR) % 24).astype(int), "n_xbad_excl": n_xbad,
                   "smear": {k: [round(float(min(v)), 2), round(float(max(v)), 2)] for k, v in smear.items()},
                   **{k: {kk: np.concatenate(vv).astype(float) for kk, vv in r.items()} for k, r in rec.items()}}
    return out


def boot(res: dict, key: str, rng) -> dict:
    """Δ = 1 − media_h(Σ CL / Σ C0) de la pérdida `key`; bootstrap por bloques de días (range_v2.boot generalizado)."""
    days = np.unique(np.concatenate([v["day"] for v in res.values()]))
    nd = len(days)
    L0, L1 = np.zeros((nd, len(res))), np.zeros((nd, len(res)))
    for j, v in enumerate(res.values()):
        di = np.searchsorted(days, v["day"])
        L0[:, j] = np.bincount(di, v["C0"][key], nd)
        L1[:, j] = np.bincount(di, v["CL"][key], nd)
    delta = 1 - np.mean(L1.sum(0) / L0.sum(0))
    nb = int(np.ceil(nd / r2.BLOCK_BOOT))
    st = rng.integers(0, nd - r2.BLOCK_BOOT + 1, (r2.N_BOOT, nb))
    ii = (st[:, :, None] + np.arange(r2.BLOCK_BOOT)).reshape(r2.N_BOOT, -1)[:, :nd]
    d = 1 - np.mean(L1[ii].sum(1) / L0[ii].sum(1), axis=1)
    return {"delta_pct": 100 * float(delta), "p_mejora": float(np.mean(d - delta >= delta)),
            "p_peor": float(np.mean(d - delta <= delta)), "ic90_pct": [100 * float(np.quantile(d, q)) for q in (0.05, 0.95)]}


def cond_dev(v: dict, k: str) -> dict:
    c, w = v[k]["c80"], v[k]["w"]
    tb = np.searchsorted(np.quantile(w, [1 / 3, 2 / 3]), w)
    ter = [float(c[tb == j].mean()) for j in range(3)]
    hr = [float(c[v["hour"] == j].mean()) for j in range(24)]
    return {"tercil": [round(x, 3) for x in ter], "dev_tercil": float(np.mean(np.abs(np.array(ter) - 0.8))),
            "dev_hora": float(np.mean(np.abs(np.array(hr) - 0.8)))}


def evaluate(res: dict, rng) -> dict:
    hz, peor = {}, []
    for hn, v in res.items():
        row = {"n": int(len(v["C0"]["pc"])), "n_xbad_excl": v["n_xbad_excl"], "smear": v["smear"]}
        for k in MODELS:
            r = v[k]
            row[k] = {"cob80": float(r["c80"].mean()), "cob_max": float(r["cu"].mean()), "cob_min": float(r["cd"].mean()),
                      "ancho80_pct": float(r["w"].mean()), "ece": reliability(r["p"], r["ev"])["ece"],
                      "pin_c": float(r["pc"].mean()), "pin_e": float(r["pe"].mean()), "brier": float(r["br"].mean())}
            if hn in ("5m", "15m", "1h"):
                row[k]["cond"] = cond_dev(v, k)
        a, b = row["C0"], row["CL"]
        for m in ("cob80", "cob_max", "cob_min"):
            if abs(b[m] - 0.8) > abs(a[m] - 0.8) + TOL_COV:
                peor.append(f"{hn} {m} {a[m]:.3f}->{b[m]:.3f}")
        if b["ece"] > a["ece"] + TOL_ECE:
            peor.append(f"{hn} ece {a['ece']:.4f}->{b['ece']:.4f}")
        if b["ancho80_pct"] > a["ancho80_pct"] * (1 + TOL_W) and abs(b["cob80"] - 0.8) >= abs(a["cob80"] - 0.8):
            peor.append(f"{hn} ancho {a['ancho80_pct']:.3f}->{b['ancho80_pct']:.3f}")
        if "cond" in a:
            for m in ("dev_tercil", "dev_hora"):
                if b["cond"][m] > a["cond"][m] + TOL_COND:
                    peor.append(f"{hn} {m} {a['cond'][m]:.3f}->{b['cond'][m]:.3f}")
        hz[hn] = row
    bs = {key: boot(res, key, rng) for key in ("pc", "pe", "br")}
    for key, b in bs.items():
        if b["delta_pct"] < TOL_PEOR or (b["delta_pct"] < 0 and b["p_peor"] < P_PEOR):
            peor.append(f"Δ_{key} {b['delta_pct']:+.3f}% p_peor={b['p_peor']:.4f}")
    mejora = [k for k, b in bs.items() if b["delta_pct"] > 0 and b["p_mejora"] < P_MEJORA]
    return {"horizontes": hz, "boot": bs, "peor": peor, "mejora_sig": mejora}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="btcintel.research.range_v3_rv0")
    ap.add_argument("--symbols", nargs="*", default=["BTCUSDT", "ETHUSDT"])
    a = ap.parse_args(argv)
    rep = {"simbolos": {}, "final_12m": {}}
    for s in a.symbols:
        blk = r2.build(r2.load(s))
        rep["simbolos"][s] = evaluate(run_symbol(blk), np.random.default_rng(r2.SEED))
        rep["final_12m"][s] = evaluate(run_symbol(blk, final_only=True), np.random.default_rng(r2.SEED))
    ok = all(not v["peor"] for v in rep["simbolos"].values()) and any(v["mejora_sig"] for v in rep["simbolos"].values())
    rep["reemplazar"] = bool(ok)
    for tag in ("simbolos", "final_12m"):
        for s, v in rep[tag].items():
            b = v["boot"]
            print(f"[{tag}] {s} Δc={b['pc']['delta_pct']:+.3f}% (p+ {b['pc']['p_mejora']:.4f}) Δe={b['pe']['delta_pct']:+.3f}% "
                  f"(p+ {b['pe']['p_mejora']:.4f}) Δb={b['br']['delta_pct']:+.3f}% (p+ {b['br']['p_mejora']:.4f}) peor={v['peor']} mejora={v['mejora_sig']}")
            for hn, r in v["horizontes"].items():
                c0, cl = r["C0"], r["CL"]
                print(f"   {hn} n={r['n']} xbad={r['n_xbad_excl']} smear C0 {r['smear']['C0']} CL {r['smear']['CL']} | cob80 {c0['cob80']:.3f}/{cl['cob80']:.3f} "
                      f"max {c0['cob_max']:.3f}/{cl['cob_max']:.3f} min {c0['cob_min']:.3f}/{cl['cob_min']:.3f} ancho {c0['ancho80_pct']:.3f}/{cl['ancho80_pct']:.3f} "
                      f"ece {c0['ece']:.4f}/{cl['ece']:.4f}" + (f" dev_t {c0['cond']['dev_tercil']:.3f}/{cl['cond']['dev_tercil']:.3f} dev_h {c0['cond']['dev_hora']:.3f}/{cl['cond']['dev_hora']:.3f}" if "cond" in c0 else ""))
    print(f"REEMPLAZAR={ok}")
    (ROOT / "data" / "range_v3_rv0.json").write_text(json.dumps(rep, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
