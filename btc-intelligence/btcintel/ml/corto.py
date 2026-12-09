"""Entrenamiento 1m/5m (ver docs/research/entrenamiento_corto.md, pre-registrado). Solo numpy/pandas; features causales al cierre de la vela i;
objetivos A (signo del retorno a h) y B (rango/|ret| a h) con entrada en open[i+1] y salida en close[i+h]."""
from __future__ import annotations

import argparse
import json
import time
import zipfile
from pathlib import Path

import numpy as np

from ..config import ROOT
from .train import apply_isotonic, auc, fit_isotonic, fit_logistic, predict_logistic

DAY = 1440
NAMES = ["r1", "r3", "r5", "r10", "r30", "d1", "d5", "d15", "cvd15", "imb5", "rv15", "rv60", "vol_rel", "vwap_d", "h_sin", "h_cos"]
TAKER_RT, MAKER_RT = 0.0010, 0.0004
EMBARGO = DAY


# ---------- datos ----------
def load_klines(sym: str, root: Path | None = None) -> dict[str, np.ndarray]:
    import pandas as pd
    root = root or ROOT / "data" / "hist" / "klines" / "1m"
    cache = ROOT / ".cache" / f"corto_{sym}.npz"
    if cache.exists():
        z = np.load(cache)
        return {k: z[k] for k in z.files}
    parts = []
    for f in sorted(root.glob(f"{sym}-1m-*.zip")):
        with zipfile.ZipFile(f) as zf, zf.open(zf.namelist()[0]) as fh:
            df = pd.read_csv(fh, header=None, usecols=[0, 1, 2, 3, 4, 5, 9], dtype="float64", comment="o")
            if not np.isfinite(df.iloc[0, 0]):   # cabecera textual
                df = df.iloc[1:]
        parts.append(df.to_numpy())
    m = np.vstack(parts)
    m = m[np.argsort(m[:, 0], kind="stable")]
    m = m[np.r_[True, np.diff(m[:, 0]) > 0]]
    a = {k: m[:, i] for i, k in enumerate(("t", "o", "h", "l", "c", "v", "bv"))}
    a["t"] = a["t"].astype("int64")
    cache.parent.mkdir(exist_ok=True)
    np.savez(cache, **a)
    return a


def _csum_win(x: np.ndarray, n: int) -> np.ndarray:
    """Suma de x[i-n+1..i] (incluye i); NaN si i < n-1."""
    cs = np.concatenate(([0.0], np.cumsum(x)))
    out = np.full(len(x), np.nan)
    out[n - 1:] = cs[n:] - cs[:-n]
    return out


def _lag(x: np.ndarray, k: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    out[k:] = x[:-k]
    return out


def build_features(a: dict) -> np.ndarray:
    """Matriz (n, 16), fila i usa solo barras <= i."""
    t, h, l, c, v, bv = (np.asarray(a[k], float) for k in ("t", "h", "l", "c", "v", "bv"))
    lc = np.log(c)
    lr = np.diff(lc, prepend=lc[0])
    f = {}
    for nm, k in (("r1", 1), ("r3", 3), ("r5", 5), ("r10", 10), ("r30", 30)):
        f[nm] = lc - _lag(lc, k)
    d = 2 * bv - v
    sd = lambda x: np.where(x > 0, x, np.nan)
    f["d1"] = d / sd(v)
    f["d5"] = _csum_win(d, 5) / sd(_csum_win(v, 5))
    f["d15"] = _csum_win(d, 15) / sd(_csum_win(v, 15))
    cv = np.cumsum(d)
    f["cvd15"] = (cv - _lag(cv, 15)) / sd(_csum_win(v, 15))   # pendiente CVD sin contar la barra i-15
    f["imb5"] = _csum_win(bv, 5) / sd(_csum_win(v, 5)) - 0.5
    ss = _csum_win(lr * lr, 15)
    f["rv15"] = np.sqrt(ss / 15)
    f["rv60"] = np.sqrt(_csum_win(lr * lr, 60) / 60)
    f["vol_rel"] = (_csum_win(v, 5) / 5) / sd(_csum_win(v, DAY) / DAY)
    # VWAP de la sesión UTC (acumulado desde 00:00 UTC), causal
    day = t // 86_400_000
    tp = (h + l + c) / 3
    pv, vv = np.cumsum(tp * v), np.cumsum(v)
    first = np.r_[True, day[1:] != day[:-1]]
    idx0 = np.maximum.accumulate(np.where(first, np.arange(len(t)), 0))
    base_pv, base_v = np.where(idx0 > 0, pv[idx0 - 1], 0.0), np.where(idx0 > 0, vv[idx0 - 1], 0.0)
    vwap = (pv - base_pv) / sd(vv - base_v)
    f["vwap_d"] = (c / vwap - 1) / np.where(f["rv60"] > 0, f["rv60"], np.nan)
    hr = (t // 60_000) % DAY / DAY * 2 * np.pi
    f["h_sin"], f["h_cos"] = np.sin(hr), np.cos(hr)
    return np.column_stack([f[k] for k in NAMES])


def build_targets(a: dict, h: int) -> dict[str, np.ndarray]:
    """Entrada open[i+1], salida close[i+h] (h barras de mantenimiento); NaN al final. Usa futuro SOLO para etiquetar."""
    o, hi, lo, c = (np.asarray(a[k], float) for k in ("o", "h", "l", "c"))
    n = len(c)
    ent = np.full(n, np.nan); ent[:-1] = o[1:]
    ex = np.full(n, np.nan); ex[:n - h] = c[h:]
    ret = ex / ent - 1
    mx, mn = np.full(n, -np.inf), np.full(n, np.inf)
    for k in range(1, h + 1):
        mx[:n - k] = np.maximum(mx[:n - k], hi[k:])
        mn[:n - k] = np.minimum(mn[:n - k], lo[k:])
    rng = np.where(np.isfinite(mx) & np.isfinite(mn), (mx - mn) / ent, np.nan)
    rng[n - h:] = np.nan
    return {"ret": ret, "range": rng}


def origins(t: np.ndarray, step: int = 5) -> np.ndarray:
    """Índices i con minuto UTC % step == step-1 (cierre de bloque de 5 m)."""
    return np.nonzero(((t // 60_000) % step) == step - 1)[0]


def year_of(t: np.ndarray) -> np.ndarray:
    return (np.asarray(t, "int64") // 1000).astype("datetime64[s]").astype("datetime64[Y]").astype(int) + 1970


def split_purged(t: np.ndarray, idx: np.ndarray, year: int, h: int, embargo: int = EMBARGO) -> tuple[np.ndarray, np.ndarray]:
    """train: orígenes con i + h + embargo barras < inicio del año test y de años previos; test: el año. Sin solapamiento por construcción."""
    yr = year_of(t[idx])
    te = idx[yr == year]
    if len(te) == 0:
        return idx[:0], te
    start = te[0]
    tr = idx[(yr < year) & (idx + h + embargo < start)]
    return tr, te


# ---------- modelos ----------
def fit_gbm(X, y, rounds=60, depth=2, lr=0.1, bins=24, lam=10.0, seed=0, reg=False):
    """GBM de histogramas (logloss si reg=False, MSE si reg=True). NaN -> 0 tras imputar mediana del train."""
    med = np.nanmedian(X, 0)
    X = np.where(np.isnan(X), med, X)
    edges = [np.unique(np.quantile(X[:, j], np.linspace(0, 1, bins + 1)[1:-1])) for j in range(X.shape[1])]
    B = np.column_stack([np.searchsorted(edges[j], X[:, j]) for j in range(X.shape[1])]).astype(np.int16)
    base = y.mean() if reg else np.log(y.mean() / (1 - y.mean()))
    F = np.full(len(y), base)
    trees = []
    for _ in range(rounds):
        if reg:
            g, hs = F - y, np.ones(len(y))
        else:
            p = 1 / (1 + np.exp(-F)); g, hs = p - y, p * (1 - p)
        tree = _grow(B, g, hs, np.arange(len(y)), depth, lam, bins)
        trees.append(tree)
        F -= lr * _apply(tree, B)
    return {"med": med, "edges": edges, "base": base, "trees": trees, "lr": lr, "reg": reg}


def _grow(B, g, hs, rows, depth, lam, bins):
    G, H = g[rows].sum(), hs[rows].sum()
    leaf = {"v": G / (H + lam)}
    if depth == 0 or len(rows) < 200:
        return leaf
    best = (0.0, None, None)
    for j in range(B.shape[1]):
        bj = B[rows, j]
        gh = np.bincount(bj, g[rows], bins)
        hh = np.bincount(bj, hs[rows], bins)
        GL, HL = np.cumsum(gh)[:-1], np.cumsum(hh)[:-1]
        gain = GL ** 2 / (HL + lam) + (G - GL) ** 2 / (H - HL + lam) - G ** 2 / (H + lam)
        k = int(np.argmax(gain))
        if gain[k] > best[0]:
            best = (float(gain[k]), j, k)
    if best[1] is None:
        return leaf
    _, j, k = best
    m = B[rows, j] <= k
    return {"j": j, "k": k, "l": _grow(B, g, hs, rows[m], depth - 1, lam, bins),
            "r": _grow(B, g, hs, rows[~m], depth - 1, lam, bins)}


def _apply(tree, B):
    out = np.empty(len(B))
    def rec(nd, rows):
        if "v" in nd:
            out[rows] = nd["v"]; return
        m = B[rows, nd["j"]] <= nd["k"]
        rec(nd["l"], rows[m]); rec(nd["r"], rows[~m])
    rec(tree, np.arange(len(B)))
    return out


def predict_gbm(m, X):
    X = np.where(np.isnan(X), m["med"], X)
    B = np.column_stack([np.searchsorted(m["edges"][j], X[:, j]) for j in range(X.shape[1])]).astype(np.int16)
    F = np.full(len(X), m["base"])
    for t in m["trees"]:
        F -= m["lr"] * _apply(t, B)
    return F if m["reg"] else 1 / (1 + np.exp(-F))


def _ok(X, *ys):
    m = np.isfinite(X).all(1)
    for y in ys:
        m &= np.isfinite(y)
    return m


def perm_p(score: np.ndarray, y: np.ndarray, stat, n: int = 1000, seed: int = 0) -> float:
    """p-valor de cola superior de stat(score, y) mezclando score (rompe la relación, conserva la distribución)."""
    rng = np.random.default_rng(seed)
    obs = stat(score, y)
    ge = sum(stat(rng.permutation(score), y) >= obs for _ in range(n))
    return float((ge + 1) / (n + 1))


# ---------- Objetivo A ----------
def run_A(a: dict, h: int, model: str, years: list[int], n_perm: int = 1000, lam: float = 100.0, q: float = 0.95) -> dict:
    t = a["t"]
    X = build_features(a)
    tg = build_targets(a, h)
    ret = tg["ret"]
    idx = origins(t)
    out = {"h": h, "model": model, "years": {}}
    all_sc = []
    for y in years:
        tr, te = split_purged(t, idx, y, h)
        tr, te = tr[_ok(X[tr], ret[tr])], te[_ok(X[te], ret[te])]
        if len(tr) < 5000 or len(te) < 1000:
            continue
        yt = (ret[tr] > 0).astype(float)
        if model == "logit":
            mdl = fit_logistic(X[tr], yt, lam)
            pr = lambda Z: predict_logistic(mdl, Z)
        else:
            sub = tr[::2]
            mdl = fit_gbm(X[sub], (ret[sub] > 0).astype(float))
            pr = lambda Z: predict_gbm(mdl, Z)
        thr = np.quantile(np.abs(pr(X[tr]) - 0.5), q)
        p = pr(X[te])
        yy = (ret[te] > 0).astype(int)
        sel = np.abs(p - 0.5) > thr
        if h > 5:   # sin solapar: un origen cada h minutos
            sel &= (te % h) < 5
        gross = np.sign(p[sel] - 0.5) * ret[te][sel]
        e = float(gross.mean()) if sel.any() else float("nan")
        pa = perm_p(p, yy, lambda s, z: auc(s, z) or 0.5, n_perm)
        out["years"][y] = {"n_test": int(len(te)), "auc": auc(p, yy), "auc_perm_p": pa, "n_trades": int(sel.sum()),
                           "exp_bruta": e, "exp_taker": e - TAKER_RT, "exp_maker": e - MAKER_RT}
        all_sc.append(np.where(sel, np.sign(p - 0.5) * ret[te], np.nan)[sel])
    g = np.concatenate(all_sc) if all_sc else np.array([])
    if len(g):
        rng = np.random.default_rng(1)
        # permutación de signos: bajo H0 (sin información) el signo de la apuesta es independiente del retorno
        obs = g.mean()
        sims = np.array([(rng.choice([-1, 1], len(g)) * np.abs(g)).mean() for _ in range(n_perm)])
        out["agg"] = {"n_trades": int(len(g)), "exp_bruta": float(obs), "exp_taker": float(obs - TAKER_RT),
                      "exp_maker": float(obs - MAKER_RT), "perm_p_bruta": float((np.sum(sims >= obs) + 1) / (n_perm + 1))}
    return out


def veredicto_A(res: dict, alpha: float = 0.0125) -> dict:
    ys = res["years"]
    if not ys or "agg" not in res:
        return {"pasa": False, "motivo": "sin datos"}
    aucs = [v["auc"] for v in ys.values() if v["auc"] is not None]
    ag = res["agg"]
    c1 = bool(aucs) and min(aucs) > 0.53
    c2 = max(ag["exp_taker"], ag["exp_maker"]) > 0
    c3 = ag["perm_p_bruta"] < alpha
    return {"pasa": bool(c1 and c2 and c3), "auc_min_gt_053": c1, "exp_neta_gt_0": bool(c2), "perm_p_lt_alpha": bool(c3)}


# ---------- Objetivo B ----------
def feats_B(a: dict, X: np.ndarray | None = None) -> tuple[np.ndarray, list[str]]:
    X = build_features(a) if X is None else X
    t, h, l, c = (np.asarray(a[k], float) for k in ("t", "h", "l", "c"))
    lc = np.log(c)
    lr = np.diff(lc, prepend=lc[0])
    j = {k: i for i, k in enumerate(NAMES)}
    rv1440 = np.sqrt(_csum_win(lr * lr, DAY) / DAY)
    eps = 1e-9
    cols = [np.log(X[:, j["rv15"]] + eps), np.log(X[:, j["rv60"]] + eps), np.log(rv1440 + eps), np.log(X[:, j["vol_rel"]] + 1e-3),
            np.log(np.abs(X[:, j["r5"]]) + 1e-5), np.log(np.abs(X[:, j["r30"]]) + 1e-5), X[:, j["h_sin"]], X[:, j["h_cos"]]]
    hr = (t // 3_600_000) % 24
    names = ["lrv15", "lrv60", "lrv1440", "lvolrel", "labs_r5", "labs_r30", "h_sin", "h_cos"]
    for k in range(24):
        cols.append((hr == k).astype(float)); names.append(f"h{k}")
    return np.column_stack(cols), names


def r2(pred, y, base):
    return float(1 - ((y - pred) ** 2).sum() / ((y - base) ** 2).sum())


def run_B(a: dict, h: int, years: list[int], lam: float = 10.0, rng_thr: float = 0.002) -> dict:
    t = a["t"]
    XB, _ = feats_B(a)
    tg = build_targets(a, h)
    idx = origins(t)
    out = {"h": h, "years": {}}
    yr_all = np.log(tg["range"] + 1e-6)
    yabs = np.log(np.abs(tg["ret"]) + 1e-6)
    for y in years:
        tr, te = split_purged(t, idx, y, h)
        ok = lambda ii: ii[_ok(XB[ii], yr_all[ii], yabs[ii])]
        tr, te = ok(tr), ok(te)
        if len(tr) < 5000 or len(te) < 1000:
            continue
        rec = {"n_test": int(len(te))}
        for nm, tgt in (("rango", yr_all), ("abs_ret", yabs)):
            mdl = fit_ridge(XB[tr], tgt[tr], lam)
            pred = predict_ridge(mdl, XB[te])
            b0 = tgt[tr].mean()
            c = np.polyfit(XB[tr][:, 1], tgt[tr], 1)           # b1: HAR de una variable (log rv60)
            b1 = np.polyval(c, XB[te][:, 1])
            rec[nm] = {"r2_vs_b0": r2(pred, tgt[te], b0), "r2_b1": r2(b1, tgt[te], b0), "r2_vs_b1": float(1 - ((tgt[te] - pred) ** 2).sum() / ((tgt[te] - b1) ** 2).sum())}
        # semáforo: P(rango >= rng_thr) con logística sobre las mismas features
        yb_tr, yb_te = (tg["range"][tr] >= rng_thr).astype(float), (tg["range"][te] >= rng_thr).astype(int)
        m = fit_logistic(XB[tr], yb_tr, lam)
        p = predict_logistic(m, XB[te])
        q1, q2 = np.quantile(p, [1 / 3, 2 / 3])
        rec["semaforo"] = {"base_rate": float(yb_te.mean()), "auc": auc(p, yb_te),
                           "tasa_bajo": float(yb_te[p <= q1].mean()), "tasa_alto": float(yb_te[p > q2].mean())}
        out["years"][y] = rec
    return out


def fit_ridge(X, y, lam):
    mu, sd = X.mean(0), X.std(0)
    sd = np.where(sd > 1e-12, sd, 1.0)
    Z = np.column_stack([np.ones(len(X)), (X - mu) / sd])
    R = lam * np.eye(Z.shape[1]); R[0, 0] = 0
    return {"w": np.linalg.solve(Z.T @ Z + R, Z.T @ y), "mu": mu, "sd": sd}


def predict_ridge(m, X):
    return np.column_stack([np.ones(len(X)), (X - m["mu"]) / m["sd"]]) @ m["w"]


def _thin(iso: dict, k: int = 60) -> dict:
    n = len(iso["x"])
    if n <= k:
        return iso
    ix = np.unique(np.linspace(0, n - 1, k).astype(int))
    return {"x": [iso["x"][i] for i in ix], "y": [iso["y"][i] for i in ix]}


def semaforo(symbols=("BTCUSDT", "ETHUSDT"), months: int = 12, cal_months: int = 3, thr: float = 0.0025, h: int = 15, lam: float = 10.0, out: Path | None = None,
             data: dict | None = None, hasta_ms: int | None = None, escribir: bool = True, verbose: bool = True) -> dict:
    """(autotrain: `data`={sym: arrays 1m} evita el caché en disco, `hasta_ms` corta el entrenamiento, `escribir=False` no toca archivos.)
    Entrena el modelo FINAL del semáforo (Objetivo B, feats_B): logística P(rango_h >= thr) + ridge del log-rango, ventana móvil `months`.
    Bloques cronológicos disjuntos: ajuste | bloque de isotónica (1.ª mitad de los últimos `cal_months`) | bloque de evaluación (2.ª mitad,
    con embargo h): la isotónica NO se ajusta sobre lo que se evalúa (AUC, brier_calibrado y tasas verde/ámbar/rojo son OOS limpios).
    El modelo final `mf` se reajusta con toda la ventana y usa SU PROPIA isotónica (ajustada con las predicciones de mf en el bloque de isotónica;
    logística de ~32 parámetros con >10^5 muestras: el sesgo in-sample de esas predicciones es despreciable). Se reporta además el AUC de la
    baseline de una sola feature (lrv60) y el lift."""
    res = {"version": 1, "fecha": time.strftime("%Y-%m-%d", time.gmtime()), "h_min": h, "umbral_rango_pct": thr * 100, "ventana_meses": months,
           "features": ["lrv15", "lrv60", "lrv1440", "lvolrel", "labs_r5", "labs_r30", "h_sin", "h_cos"] + [f"h{k}" for k in range(24)],
           "cortes": {"verde": 0.8, "ambar": 0.5}, "simbolos": {}}
    for s in symbols:
        a = data[s] if data and s in data else load_klines(s)
        t = a["t"]
        XB, _ = feats_B(a)
        tg = build_targets(a, h)
        idx = origins(t)
        ym = np.log(tg["range"] + 1e-6)
        yb = (tg["range"] >= thr).astype(float)
        end = t[-1] - h * 60_000
        if hasta_ms is not None:
            end = min(end, int(hasta_ms))
        ms = 30 * DAY * 60_000          # 30 días en ms
        t0, tc = end - months * ms, end - cal_months * ms
        win = idx[(t[idx] >= t0) & (t[idx] <= end)]
        win = win[_ok(XB[win], ym[win])]
        tr = win[t[win] < tc - (h + DAY) * 60_000]
        cal = win[t[win] >= tc]
        tm = tc + (end - tc) // 2                                # frontera bloque isotónica | bloque de evaluación
        te1 = cal[t[cal] < tm]
        te = cal[t[cal] >= tm + h * 60_000]
        m = fit_logistic(XB[tr], yb[tr], lam)
        iso_m = fit_isotonic(predict_logistic(m, XB[te1]), yb[te1])
        pte = predict_logistic(m, XB[te])
        pc = apply_isotonic(iso_m, pte)
        ece = float(((pc - yb[te]) ** 2).mean())
        qs = np.quantile(pte, np.linspace(0, 1, 11))
        dec = np.clip(np.searchsorted(qs, pte, side="right") - 1, 0, 9)
        # rango esperado (%) por prob. calibrada: mediana empírica OOS del rango en cada decil
        rx = [float(np.mean(pc[dec == d])) for d in range(10)]
        ry = [float(np.median(tg["range"][te][dec == d]) * 100) for d in range(10)]
        ry = list(np.maximum.accumulate(ry))
        verde, ambar = res["cortes"]["verde"], res["cortes"]["ambar"]
        gp = lambda lo, hi: (lambda k: {"n": int(k.sum()), "tasa_real": float(yb[te][k].mean()) if k.sum() else None})((pc >= lo) & (pc < hi))
        mf = fit_logistic(XB[win], yb[win], lam)
        iso = fit_isotonic(predict_logistic(mf, XB[te1]), yb[te1])           # isotónica PROPIA de mf
        rf = fit_ridge(XB[win], ym[win], lam)
        a_m, a_b = auc(pte, yb[te].astype(int)), auc(XB[te][:, 1], yb[te].astype(int))      # columna 1 = lrv60
        res["simbolos"][s] = {
            "logit": {k: np.asarray(v).tolist() for k, v in mf.items()}, "ridge": {k: np.asarray(v).tolist() for k, v in rf.items()},
            "iso": _thin(iso), "rango_x": rx, "rango_y_pct": ry,
            "oos": {"n": int(len(te)), "desde": time.strftime("%Y-%m-%d", time.gmtime(t[te[0]] / 1000)), "hasta": time.strftime("%Y-%m-%d", time.gmtime(t[te[-1]] / 1000)),
                    "n_isotonica": int(len(te1)), "auc": a_m, "auc_baseline_lrv60": a_b, "lift_auc_vs_lrv60": None if a_m is None or a_b is None else a_m - a_b,
                    "base_rate": float(yb[te].mean()), "brier_calibrado": ece,
                    "verde": gp(verde, 2), "ambar": gp(ambar, verde), "rojo": gp(-1, ambar)},
            "n_entrenamiento": int(len(win)), "ult_vela_ms": int(t[-1])}
        if verbose:
            print(s, json.dumps(res["simbolos"][s]["oos"]), flush=True)
    if not escribir:
        return res
    for dst in (out or ROOT / "data" / "semaforo.json", Path(__file__).resolve().parents[1] / "validated" / "semaforo.json"):
        if not _no_empeora(dst, res):                 # solo instala si no empeora OOS; si no, deja el archivo igual
            res.setdefault("no_instalado", []).append(str(dst))
            continue
        Path(dst).parent.mkdir(exist_ok=True)
        Path(dst).write_text(json.dumps(res, indent=1, default=float))
    return res


def _no_empeora(dst, res: dict, tol: float = 0.005) -> bool:
    """True si `dst` no existe o el AUC OOS nuevo >= el del archivo existente - tol en cada símbolo común."""
    try:
        old = json.loads(Path(dst).read_text())
    except (OSError, ValueError):
        return True
    for s, m in res["simbolos"].items():
        a0, a1 = ((old.get("simbolos") or {}).get(s) or {}).get("oos", {}).get("auc"), m["oos"]["auc"]
        if a0 is not None and a1 is not None and a1 < a0 - tol:
            return False
    return True


def main(argv=None) -> dict:
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["semaforo"]:
        return semaforo()
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT"])
    ap.add_argument("--years", nargs="+", type=int, default=[2022, 2023, 2024, 2025, 2026])
    ap.add_argument("--perm", type=int, default=1000)
    ap.add_argument("--out", default=str(ROOT / "data" / "ml_corto_report.json"))
    ns = ap.parse_args(argv)
    rep = {}
    for s in ns.symbols:
        t0 = time.time()
        a = load_klines(s)
        rep[s] = {"n_1m": int(len(a["t"])), "gaps": int((np.diff(a["t"]) != 60_000).sum()), "A": [], "B": []}
        for h in (5, 15):
            for md in ("logit", "gbm"):
                r = run_A(a, h, md, ns.years, ns.perm)
                r["veredicto"] = veredicto_A(r, 0.0125)
                rep[s]["A"].append(r)
                print(s, "A", h, md, r.get("agg"), r["veredicto"], f"{time.time()-t0:.0f}s", flush=True)
            rb = run_B(a, h, ns.years)
            rep[s]["B"].append(rb)
            print(s, "B", h, json.dumps(rb["years"])[:400], flush=True)
    Path(ns.out).parent.mkdir(exist_ok=True)
    Path(ns.out).write_text(json.dumps(rep, indent=1, default=float))
    return rep


if __name__ == "__main__":
    main()
