"""python -m btcintel.ml.train --months 2025-12 ... [--tf 1h|15m] [--mode dir|meta|both]  ->  data/ml_report.json + models/*.json

Walk-forward mensual PURGADO: para probar el mes M solo se entrena con muestras cuya etiqueta TERMINÓ antes de
inicio(M) - embargo. Dentro del entrenamiento: tramo 'fit' (logística L2) y tramo 'cal' posterior (calibración isotónica,
elección de lambda y umbral); las muestras de 'fit' terminan antes de que empiece 'cal'. Sin numpy extra ni sklearn."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from ..config import ROOT
from ..research.harness import COST, Market, month_of
from .features import NAMES, build_features, label_side, load_bars_tf, matrix

H_MS = 3_600_000
LAMBDAS = (1.0, 10.0, 100.0, 1000.0)


# ---------- modelos ----------
def fit_logistic(X: np.ndarray, y: np.ndarray, lam: float, iters: int = 30) -> dict:
    mu, sd = X.mean(0), X.std(0)
    sd = np.where(sd > 1e-12, sd, 1.0)
    Z = np.column_stack([np.ones(len(X)), (X - mu) / sd])
    w = np.zeros(Z.shape[1])
    reg = lam * np.eye(Z.shape[1])
    reg[0, 0] = 0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(Z @ w, -30, 30)))
        g = Z.T @ (p - y) + reg @ w
        Hm = (Z * (p * (1 - p))[:, None]).T @ Z + reg + 1e-8 * np.eye(len(w))
        step = np.linalg.solve(Hm, g)
        w -= step
        if np.abs(step).max() < 1e-7:
            break
    return {"w": w, "mu": mu, "sd": sd}


def predict_logistic(m: dict, X: np.ndarray) -> np.ndarray:
    z = np.column_stack([np.ones(len(X)), (X - m["mu"]) / m["sd"]]) @ m["w"]
    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


def fit_isotonic(p: np.ndarray, y: np.ndarray) -> dict:
    """Pool-Adjacent-Violators sobre p ordenado; devuelve nudos (x, y) para interpolación lineal."""
    o = np.argsort(p, kind="stable")
    xs, ys = p[o], y[o].astype(float)
    vals, wts, ends = [], [], []
    for i in range(len(xs)):
        vals.append(ys[i]); wts.append(1.0); ends.append(xs[i])
        while len(vals) > 1 and vals[-2] >= vals[-1]:
            w = wts[-2] + wts[-1]
            vals[-2] = (vals[-2] * wts[-2] + vals[-1] * wts[-1]) / w
            wts[-2], ends[-2] = w, ends[-1]
            vals.pop(); wts.pop(); ends.pop()
    return {"x": [float(e) for e in ends], "y": [float(v) for v in vals]}


def apply_isotonic(iso: dict, p: np.ndarray) -> np.ndarray:
    return np.interp(p, iso["x"], iso["y"])


def auc(p: np.ndarray, y: np.ndarray) -> float | None:
    pos, neg = int((y == 1).sum()), int((y == 0).sum())
    if pos < 5 or neg < 5:
        return None
    r = np.argsort(np.argsort(p, kind="stable"), kind="stable") + 1.0
    _, inv, cnt = np.unique(p, return_inverse=True, return_counts=True)   # empates -> rango medio
    sums = np.bincount(inv, weights=r)
    r = (sums / cnt)[inv]
    return float((r[y == 1].sum() - pos * (pos + 1) / 2) / (pos * neg))


def logloss(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


# ---------- muestras ----------
class Arm:
    """Un conjunto de muestras con un modelo propio (lado long, lado short o meta-etiqueta)."""

    def __init__(self, name, t, X, y, R, t_exit):
        ok = np.isfinite(X).all(1) & np.isfinite(y) & np.isfinite(R)
        self.name = name
        self.t, self.X, self.y, self.R, self.te = t[ok], X[ok], y[ok], R[ok], t_exit[ok]


def train_fold(arm: Arm, test_start: int, embargo_ms: int, min_train: int = 300):
    """Entrena con muestras cuya etiqueta terminó antes de test_start - embargo. Devuelve modelo calibrado o None."""
    tr = np.where(arm.te < test_start - embargo_ms)[0]
    if len(tr) < min_train:
        return None
    c0 = np.quantile(arm.t[tr], 0.75)
    fit = tr[arm.te[tr] < c0]                 # purga entre fit y cal
    cal = tr[arm.t[tr] >= c0]
    if len(fit) < 200 or len(cal) < 60 or len(set(arm.y[fit])) < 2:
        return None
    best, bl = None, 1e9
    for lam in LAMBDAS:
        m = fit_logistic(arm.X[fit], arm.y[fit], lam)
        ll = logloss(predict_logistic(m, arm.X[cal]), arm.y[cal])
        if ll < bl:
            best, bl = (m, lam), ll
    m, lam = best
    pc_raw = predict_logistic(m, arm.X[cal])
    iso = fit_isotonic(pc_raw, arm.y[cal])
    pc = apply_isotonic(iso, pc_raw)
    # umbral elegido SOLO con train (tramo cal): máximo R medio con >= 30 muestras y R medio > 0
    thr, bestr = float("inf"), 0.0
    for q in np.linspace(0.5, 0.95, 10):
        th = float(np.quantile(pc, q))
        sel = pc >= th
        if sel.sum() >= 30 and arm.R[cal][sel].mean() > bestr:
            thr, bestr = th, float(arm.R[cal][sel].mean())
    return {"m": m, "lam": lam, "iso": iso, "thr": thr, "base_rate": float(arm.y[tr].mean()), "n_train": int(len(tr))}


def predict(model: dict, X: np.ndarray) -> np.ndarray:
    return apply_isotonic(model["iso"], predict_logistic(model["m"], X))


def simulate_policy(events: list[tuple[int, int, float, float, float]]) -> list[tuple[int, float]]:
    """events: (t, t_exit, p, thr, R) ordenados por t. Una posición a la vez; toma el de mayor p-thr en el mismo t."""
    out, busy = [], -1
    for t, te, p, thr, R in events:
        if t <= busy or p < thr:
            continue
        out.append((t, R))
        busy = te
    return out


def walk_forward(arms: list[Arm], months: list[str], embargo_h: int = 24, min_train_months: int = 3, n_perm: int = 1000,
                 seed: int = 0) -> dict:
    allt = np.concatenate([a.t for a in arms])
    tests = [mo for mo in sorted({month_of(int(x)) for x in allt})][min_train_months:]
    emb = embargo_h * H_MS
    ev, pool = [], {a.name: {"p": [], "y": [], "mes": [], "R": []} for a in arms}
    for mo in tests:
        s = int(np.datetime64(mo, "ms").astype(np.int64))
        e = int(np.datetime64(str(np.datetime64(mo, "M") + np.timedelta64(1, "M")), "ms").astype(np.int64))
        for a in arms:
            md = train_fold(a, s, emb)
            if md is None:
                continue
            idx = np.where((a.t >= s) & (a.t < e))[0]
            if not len(idx):
                continue
            p = predict(md, a.X[idx])
            for j, i in enumerate(idx):
                ev.append((int(a.t[i]), int(a.te[i]), float(p[j]), md["thr"], float(a.R[i]), a.name))
            pool[a.name]["p"] += list(p); pool[a.name]["y"] += list(a.y[idx]); pool[a.name]["R"] += list(a.R[idx])
            pool[a.name]["mes"] += [mo] * len(idx)
            pool[a.name].setdefault("base", []).append(md["base_rate"])
            pool[a.name].setdefault("thr", []).append(md["thr"])
    out: dict = {"meses_oos": tests, "brazos": {}}
    for name, d in pool.items():
        if not d["p"]:
            out["brazos"][name] = {"n": 0}
            continue
        p, y, mes = np.array(d["p"]), np.array(d["y"]), np.array(d["mes"])
        # Brier vs tasa base de train de cada mes
        base = np.concatenate([np.full((mes == mo).sum(), b) for mo, b in zip(sorted(set(mes)), d["base"], strict=False)])
        brier, brier0 = float(np.mean((p - y) ** 2)), float(np.mean((base - y) ** 2))
        bins = np.linspace(0, 1, 11)
        bi = np.clip(np.digitize(p, bins) - 1, 0, 9)
        rel = [{"p_media": round(float(p[bi == k].mean()), 3), "frec": round(float(y[bi == k].mean()), 3), "n": int((bi == k).sum())}
               for k in range(10) if (bi == k).sum() >= 20]
        am = {mo: auc(p[mes == mo], y[mes == mo]) for mo in sorted(set(mes))}
        out["brazos"][name] = {"n": int(len(p)), "tasa_base_oos": round(float(y.mean()), 4), "auc_oos": auc(p, y),
                               "auc_por_mes": {k: (round(v, 3) if v is not None else None) for k, v in am.items()},
                               "brier": round(brier, 5), "brier_base": round(brier0, 5), "fiabilidad": rel,
                               "umbrales_por_mes": [round(x, 3) if np.isfinite(x) else None for x in d["thr"]]}
    ev.sort(key=lambda x: x[0])
    taken = simulate_policy([(t, te, p, thr, R) for t, te, p, thr, R, _ in ev])
    Rs = np.array([r for _, r in taken])
    mes_tr = [month_of(t) for t, _ in taken]
    res = {"n_trades": int(len(Rs)), "exp_r_neta": round(float(Rs.mean()), 4) if len(Rs) else None,
           "por_mes": {mo: {"n": mes_tr.count(mo), "exp_r": round(float(Rs[[m == mo for m in mes_tr]].mean()), 3)}
                       for mo in sorted(set(mes_tr))}}
    # base: todas las muestras OOS con la misma política una-posición (p=1, thr=0) y el mismo conjunto de eventos
    base_tr = simulate_policy([(t, te, 1.0, 0.0, R) for t, te, p, thr, R, _ in ev])
    res["sin_filtro_n"] = len(base_tr)
    res["sin_filtro_exp_r"] = round(float(np.mean([r for _, r in base_tr])), 4) if base_tr else None
    # permutación de etiquetas: se barajan las p entre muestras OOS (misma política, umbrales y R reales)
    if len(Rs) >= 5 and n_perm:
        rng = np.random.default_rng(seed)
        ps = np.array([e[2] for e in ev]); thrs = np.array([e[3] for e in ev])
        means = []
        for _ in range(n_perm):
            pp = ps[rng.permutation(len(ps))]
            elig = np.where(pp >= thrs)[0]
            tk, busy = [], -1
            for i in elig:
                if ev[i][0] <= busy:
                    continue
                tk.append(ev[i][4]); busy = ev[i][1]
            means.append(np.mean(tk) if tk else 0.0)
        means = np.array(means)
        res["p_permutacion"] = round(float((np.sum(means >= Rs.mean()) + 1) / (n_perm + 1)), 4)
        res["azar_r_medio"] = round(float(means.mean()), 4)
    out["politica"] = res
    return out


def criterio(wf: dict) -> dict:
    pol = wf["politica"]
    aucs = [b["auc_oos"] for b in wf["brazos"].values() if b.get("auc_oos") is not None]
    por_mes = [v for b in wf["brazos"].values() for v in b.get("auc_por_mes", {}).values() if v is not None]
    c = {"auc_oos_gt_055": bool(aucs and min(aucs) > 0.55),
         "auc_estable_75pct_meses_gt_050": bool(por_mes and np.mean(np.array(por_mes) > 0.5) >= 0.75),
         "exp_r_neta_gt_0": bool(pol.get("exp_r_neta") is not None and pol["exp_r_neta"] > 0),
         "p_perm_lt_001": bool(pol.get("p_permutacion") is not None and pol["p_permutacion"] < 0.01),
         "n_trades_ge_100": bool(pol["n_trades"] >= 100)}
    c["recomendar_activar"] = all(c.values())
    return c


# ---------- construcción de datos ----------
def build_arms(bars1m, tf_ms: int, mode: str, k_stop=1.5, rr=2.0, horizon_h=48, cost=COST):
    m = Market(bars1m)
    a = load_bars_tf(bars1m, tf_ms)
    bias = None
    if tf_ms == H_MS:
        from ..bias import score_series
        bias = score_series(m.ah)
    f = build_features(a, tf_ms, bias)
    names = NAMES if bias is not None else [n for n in NAMES if n not in ("bias", "estructura", "tendencia", "flujo")]
    X = matrix(f, names)
    tc = a["t"].astype(np.int64) + tf_ms
    arms = []
    if mode in ("dir", "both"):
        for d, nm in ((1, "long"), (-1, "short")):
            lb = label_side(m, tc, f["atr_pct"], d, k_stop, rr, horizon_h, cost)
            arms.append(Arm(nm, tc, X, lb["y"], lb["net_r"], lb["t_exit"]))
    if mode in ("meta", "both") and tf_ms == H_MS:
        from ..research.candidates import D_SetupActual
        from ..research.harness import SP_MAX, SP_MIN, sim
        D = D_SetupActual(m)
        rows = []
        for k, t in enumerate(tc):
            s = D.señal(int(t)) if k >= 24 * 30 else None
            if not s:
                continue
            e, st = s["entry"], s["stop"]
            sp = abs(e - st) / e
            d = int(s["dir"])
            if not (SP_MIN <= sp <= SP_MAX) or (st - e) * d >= 0:
                continue
            r = sim(m, int(t), d, sp, rr * sp, horizon_h, cost)
            if r:
                rows.append((k, d, sp, r["net_r"], r["t_exit"]))
        if rows:
            ks = np.array([r[0] for r in rows]); ds = np.array([r[1] for r in rows], float)
            Xm = np.column_stack([X[ks], ds, X[ks] * ds[:, None], np.array([r[2] for r in rows])])
            R = np.array([r[3] for r in rows])
            arms.append(Arm("meta_D", tc[ks], Xm, (R > 0).astype(float), R, np.array([r[4] for r in rows], float)))
    return arms, names


def final_model(arm: Arm, names: list[str], out: Path) -> None:
    md = train_fold(arm, int(arm.te.max()) + 1, 0)
    if md is None:
        return
    j = {"brazo": arm.name, "features": names, "w": md["m"]["w"].tolist(), "mu": md["m"]["mu"].tolist(),
         "sd": md["m"]["sd"].tolist(), "lambda": md["lam"], "iso": md["iso"], "umbral_p": md["thr"] if np.isfinite(md["thr"]) else None,
         "tasa_base": md["base_rate"], "t": int(time.time())}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(j))


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(prog="btcintel.ml.train")
    ap.add_argument("--months", nargs="+", required=True)
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--tf", default="1h", choices=["15m", "1h"])
    ap.add_argument("--mode", default="both", choices=["dir", "meta", "both"])
    ap.add_argument("--perm", type=int, default=1000)
    ap.add_argument("--out", default=str(ROOT / "data" / "ml_report.json"))
    a = ap.parse_args(argv)
    from ..backtest.data import load_klines
    bars = load_klines(a.symbol, "1m", a.months)
    tf = {"15m": 900_000, "1h": H_MS}[a.tf]
    rep = {"datos_reales": True, "fuente": "Binance USD-M klines 1m (data.binance.vision)", "meses": a.months, "tf": a.tf,
           "costo_por_lado": COST, "etiqueta": "triple barrera stop=1.5*ATR14, tp=2*stop, horizonte 48h, entrada al open del 1m siguiente",
           "t": int(time.time()), "modos": {}}
    modos = [("dir", "dir"), ("meta", "meta")] if a.mode == "both" else [(a.mode, a.mode)]
    for key, mode in modos:
        arms, names = build_arms(bars, tf, mode)
        if not arms:
            continue
        wf = walk_forward(arms, a.months, n_perm=a.perm)
        wf["criterio"] = criterio(wf)
        rep["modos"][key] = wf
        for arm in arms:
            final_model(arm, names if arm.X.shape[1] == len(names) else ["meta"] + names, ROOT / "models" / f"ml_{a.tf}_{arm.name}.json")
        pol = wf["politica"]
        print(f"[{a.tf}/{key}] trades={pol['n_trades']} expR={pol['exp_r_neta']} p_perm={pol.get('p_permutacion')} "
              f"sin_filtro={pol['sin_filtro_exp_r']} AUC={[b.get('auc_oos') for b in wf['brazos'].values()]} -> {wf['criterio']['recomendar_activar']}")
    p = Path(a.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rep, indent=1, ensure_ascii=False, default=float))
    return rep


if __name__ == "__main__":
    main()
