"""Validación walk-forward de btcintel.rangecast (pre-registro en docs/research/rango.md).

Uso: python3 -m btcintel.research.range_bt [--symbols BTCUSDT ETHUSDT] [--synthetic] [--out data/rangecast.json]
Genera data/rangecast.json: por símbolo y horizonte, métricas OOS, flag `usar` y el modelo final (ajuste con todo el dato).
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from .. import rangecast as rc
from .. import volmodel as vm
from ..config import ROOT

TOL_COV = 0.03
ECE_MAX = 0.03
DIST_K = (0.5, 1.0, 1.5, 2.0)      # niveles de prueba: k × sigma_unc (fijo por horizonte, neutral a ambos modelos)
START_MONTHS = 18
REFIT_DAYS = 90


def load_bars(symbol: str) -> dict:
    p = ROOT / "data" / "hist" / f"levels_bt_{symbol}.npz"
    if p.exists():
        z = np.load(p)
        return {k: z[k] for k in ("t", "h", "l", "c")}
    from ..backtest.data import load_klines, CACHE
    files = sorted((CACHE / "klines" / "1m").glob(f"{symbol}-1m-*.zip"))
    bars = load_klines(symbol, "1m", [f.stem.split("-1m-")[1] for f in files])
    return {k: np.array([getattr(b, k) for b in bars], float) for k in ("t", "h", "l", "c")}


def pinball(y, qhat, q):
    d = y - qhat
    return np.maximum(q * d, (q - 1) * d)


def reliability(p: np.ndarray, e: np.ndarray, nb: int = 10) -> dict:
    """Deciles de prob. predicha: frecuencia observada; ECE ponderado."""
    edges = np.quantile(p, np.linspace(0, 1, nb + 1))
    b = np.clip(np.searchsorted(edges, p, side="right") - 1, 0, nb - 1)
    rows, ece = [], 0.0
    for i in range(nb):
        m = b == i
        if m.sum() == 0:
            continue
        rows.append({"p_media": float(p[m].mean()), "freq": float(e[m].mean()), "n": int(m.sum())})
        ece += m.mean() * abs(p[m].mean() - e[m].mean())
    return {"deciles": rows, "ece": float(ece)}


def walk_forward(blk: dict, h: int, start_months=START_MONTHS, refit_days=REFIT_DAYS, years=True) -> dict | None:
    ds = rc.dataset(blk, h)
    o = ds["o"]
    if len(o) < 2 * rc.MIN_FIT:
        return None
    per_day = 24 * 3600 * 1000 // (rc.STEP * vm.BLOCK_MS)           # orígenes por día
    s = int(start_months * 30 * per_day)
    step = refit_days * per_day
    gap = int(np.ceil(h / rc.STEP)) + 1
    rec = {k: [] for k in ("idx", "sig", "sigb", "qU", "qD", "qC", "bqC", "bqU", "bqD", "pu", "pd", "bpu", "bpd", "unc")}
    while s < len(o):
        e = min(s + step, len(o))
        sub = {k: (v[:s - gap] if isinstance(v, np.ndarray) else v) for k, v in ds.items()}
        m = rc.fit(sub)
        if m is None:
            s = e
            continue
        te = np.arange(s, e)
        okt = np.isfinite(ds["X"][te]).all(1) & np.isfinite(ds["base"][te]) & (ds["base"][te] > 0)
        te = te[okt]
        sig = np.sqrt(vm.har_pred(ds["X"][te], m) * h)
        sigb = np.sqrt(ds["base"][te] * h)
        rec["idx"].append(te); rec["sig"].append(sig); rec["sigb"].append(sigb)
        rec["qU"].append(np.outer(sig, m["q"]["U"])); rec["qD"].append(np.outer(sig, m["q"]["D"]))
        rec["qC"].append(np.outer(sig, m["qc"])); rec["bqC"].append(np.outer(sigb, m["base"]["qc"]))
        rec["bqU"].append(np.outer(sigb, m["base"]["q"]["U"])); rec["bqD"].append(np.outer(sigb, m["base"]["q"]["D"]))
        # prob de toque para niveles a k*sigma_unc (log-distancia fija) arriba y abajo
        pu, pd, bpu, bpd, unc = [], [], [], [], []
        for k in DIST_K:
            L = k * m["sigma_unc"]
            pu.append(rc.surv(m["surv"]["U"], L / sig)); pd.append(rc.surv(m["surv"]["D"], L / sig))
            bpu.append(rc.surv(m["base"]["surv"]["U"], L / sigb)); bpd.append(rc.surv(m["base"]["surv"]["D"], L / sigb))
            unc.append(L)
        for key, v in (("pu", pu), ("pd", pd), ("bpu", bpu), ("bpd", bpd)):
            rec[key].append(np.array(v).T)
        rec["unc"].append(np.tile(unc, (len(te), 1)))
        s = e
    if not rec["idx"]:
        return None
    cat = {k: np.concatenate(v) for k, v in rec.items()}
    i = cat["idx"]
    U, D = ds["U"][i], ds["D"][i]
    yr = (blk["t"][o[i]] // 31_556_952_000 + 1970).astype(int) if "t" in blk else np.zeros(len(i), int)

    def cover(qU, qD):
        return float(np.mean((U >= qU[:, 0]) & (U <= qU[:, 2]))), float(np.mean((D >= qD[:, 0]) & (D <= qD[:, 2])))

    def pin(qU, qD):
        return float(np.mean([pinball(U, qU[:, j], q).mean() + pinball(D, qD[:, j], q).mean() for j, q in enumerate(rc.QS)]))

    R = ds["R"][i]

    def pinc(qC):
        return float(np.mean([pinball(R, qC[:, j], q).mean() for j, q in enumerate(rc.QC)]))

    cu, cd = cover(cat["qU"], cat["qD"])
    out = {"n_oos": int(len(i)), "cobertura": {"max": cu, "min": cd},
           "pinball": {"har": pin(cat["qU"], cat["qD"]), "base_vol24h": pin(cat["bqU"], cat["bqD"])}}
    out["pinball"]["mejora_pct"] = 100 * (1 - out["pinball"]["har"] / out["pinball"]["base_vol24h"])
    ev = np.concatenate([(U[:, None] >= cat["unc"]), (D[:, None] >= cat["unc"])]).astype(float)
    p = np.concatenate([cat["pu"], cat["pd"]])
    pb = np.concatenate([cat["bpu"], cat["bpd"]])
    clim = ev.mean(0)
    out["cierre"] = {"cobertura_80": float(np.mean((R >= cat["qC"][:, 0]) & (R <= cat["qC"][:, 4]))),
                     "cobertura_50": float(np.mean((R >= cat["qC"][:, 1]) & (R <= cat["qC"][:, 3]))),
                     "pinball": pinc(cat["qC"]), "pinball_base": pinc(cat["bqC"])}
    out["cierre"]["mejora_pct"] = 100 * (1 - out["cierre"]["pinball"] / out["cierre"]["pinball_base"])
    out["brier"] = {"har": float(np.mean((p - ev) ** 2)), "base_vol24h": float(np.mean((pb - ev) ** 2)),
                    "climatologia": float(np.mean((clim[None, :] - ev) ** 2))}
    out["brier"]["mejora_pct"] = 100 * (1 - out["brier"]["har"] / out["brier"]["base_vol24h"])
    out["calibracion"] = reliability(p.ravel(), ev.ravel())
    out["por_ano"] = {}
    for y in sorted(set(yr)):
        mk = yr == y
        if mk.sum() < 100:
            continue
        mk2 = np.concatenate([mk, mk])
        cu_, cd_ = float(np.mean((U[mk] >= cat["qU"][mk, 0]) & (U[mk] <= cat["qU"][mk, 2]))), float(np.mean((D[mk] >= cat["qD"][mk, 0]) & (D[mk] <= cat["qD"][mk, 2])))
        out["por_ano"][int(y)] = {"n": int(mk.sum()), "cob_max": cu_, "cob_min": cd_,
                                  "brier_har": float(np.mean((p[mk2] - ev[mk2]) ** 2)), "brier_base": float(np.mean((pb[mk2] - ev[mk2]) ** 2))}
    return out


def decide(oos: dict | None, real: bool) -> tuple[bool, str]:
    if oos is None:
        return False, "datos insuficientes"
    why = []
    for k, v in oos["cobertura"].items():
        if abs(v - 0.80) > TOL_COV:
            why.append(f"cobertura {k} {v:.3f} fuera de 0.80±{TOL_COV}")
    c = oos.get("cierre")
    if not c:
        why.append("sin validación de cierre")
    else:
        if abs(c["cobertura_80"] - 0.80) > TOL_COV:
            why.append(f"cobertura cierre {c['cobertura_80']:.3f} fuera de 0.80±{TOL_COV}")
        if c["pinball"] >= c["pinball_base"]:
            why.append("pinball de cierre no mejora al baseline")
    if oos["pinball"]["har"] >= oos["pinball"]["base_vol24h"]:
        why.append("pinball no mejora al baseline vol 24h")
    if oos["brier"]["har"] >= oos["brier"]["base_vol24h"]:
        why.append("Brier de toque no mejora al baseline")
    if oos["calibracion"]["ece"] > ECE_MAX:
        why.append(f"ECE {oos['calibracion']['ece']:.3f} > {ECE_MAX}")
    if not real:
        why.append("datos no reales")
    return not why, "; ".join(why) or "validado fuera de muestra"


def evaluate(bars_by_symbol: dict, real: bool, **kw) -> dict:
    res = {"usar": False, "motivo": "", "datos_reales": bool(real), "generado": int(time.time()), "fit_version": rc.FIT_VERSION, "simbolos": {}}
    razones = []
    for sym, bars in bars_by_symbol.items():
        blk = rc.blocks(bars)
        res["simbolos"][sym] = {}
        for name, h in rc.HORIZONS.items():
            oos = walk_forward(blk, h, **kw)
            m = rc.fit(rc.dataset(blk, h))
            ok, why = decide(oos, real)
            ok = ok and m is not None
            res["simbolos"][sym][name] = {"usar": ok, "motivo": why, "oos": oos, "modelo": m}
            if not ok:
                razones.append(f"{sym} {name}: {why}")
    res["usar"] = any(v["usar"] for d in res["simbolos"].values() for v in d.values())      # por horizonte manda `usar` de cada uno
    res["motivo"] = " | ".join(razones) or "validado"
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="btcintel.research.range_bt")
    ap.add_argument("--symbols", nargs="*", default=["BTCUSDT", "ETHUSDT"])
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "data" / "rangecast.json"))
    a = ap.parse_args(argv)
    if a.synthetic:
        data, real = {"SYNTH": vm.synthetic_bars(60 * 24 * 900)}, False
    else:
        data, real = {s: load_bars(s) for s in a.symbols}, True
    res = evaluate(data, real)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1))
    print(f"usar={res['usar']} | {res['motivo']}")
    for s, d in res["simbolos"].items():
        for n, v in d.items():
            o = v["oos"]
            if o:
                print(f"{s} {n}: n={o['n_oos']} cob max/min={o['cobertura']['max']:.3f}/{o['cobertura']['min']:.3f} "
                      f"cierre cob={o['cierre']['cobertura_80']:.3f} pin {o['cierre']['mejora_pct']:+.1f}% | ext pin {o['pinball']['mejora_pct']:+.1f}% brier {o['brier']['mejora_pct']:+.1f}% ece={o['calibracion']['ece']:.3f} usar={v['usar']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
