"""Aprendizaje de pesos de los detectores (regresión logística L2, solo numpy) con validación honesta.

Diseño anti-sobreajuste:
- Pocas columnas (una por detector/kind con valor d·s) y regularización L2 elegida con validación interna TEMPORAL.
- Estandarización (media/escala) ajustada SOLO con el tramo de entrenamiento de cada ajuste.
- Walk-forward con PURGA (se quitan del entrenamiento las h velas previas al bloque de prueba, cuyas etiquetas
  miran dentro del bloque) y EMBARGO (h velas tras el bloque, relevante si se entrena con datos posteriores).
- El umbral de operación |p−0.5| y la regularización se eligen con predicciones fuera de muestra INTERNAS al entrenamiento.
- Métricas con muestras NO solapadas (una cada h velas), comparadas con la línea base de pesos fijos (signals.combine)
  convertida a probabilidad con 1 parámetro logístico ajustado en entrenamiento.
- Significancia: bootstrap por bloques (diferencias pareadas) y desplazamiento circular del predictor (nula sin información).
- "usar": true SOLO si supera a la línea base en log-loss y en retorno neto con p < 0.05 y el neto es positivo.

Uso:  python -m btcintel.learn --months 2026-06 2026-07 --horizons 5m 15m 1h   |   python -m btcintel.learn --synthetic
"""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np

from .bars import Bar, bars_to_arrays
from .config import ROOT, Settings
from .features import Evidence, bar_evidence, compute

# Columnas: (detector, kind). Solo los detectores con dirección; la compresión (dir 0) no aporta signo.
COLUMNS: list[str] = [
    "flujo_agresivo|anticipa", "flujo_agresivo|confirma", "volumen_anormal|confirma", "absorcion|anticipa",
    "divergencia_cvd|anticipa", "ruptura|confirma", "trampa|anticipa", "tendencia|confirma", "rsi_extremo|contexto",
]
_COL_IDX = {c: j for j, c in enumerate(COLUMNS)}
WARM = 400
LAMBDAS = (0.1, 1.0, 10.0, 100.0, 1000.0, 10000.0)      # fuerza L2 (sobre pesos estandarizados, suma de log-verosimilitud)
THR_GRID = (0.01, 0.02, 0.03, 0.05, 0.08, 0.12)         # umbral sobre |p − 0.5|
_EPS = 1e-6


# ----------------------------------------------------------------------------- características

def evidence_vector(evs: list[Evidence]) -> np.ndarray:
    """Vector d·s por columna (detector|kind). Evidencias sin dirección o desconocidas se ignoran."""
    x = np.zeros(len(COLUMNS))
    for e in evs:
        j = _COL_IDX.get(f"{e.key}|{e.kind}")
        if j is not None and e.direction:
            x[j] += e.direction * e.strength
    return x


def build_dataset(bars: list[Bar], h: int, k_sigma: float = 1.5) -> dict:
    """Matriz causal: la fila i usa solo velas <= i. Etiqueta: retorno de la apertura i+1 al cierre i+h."""
    a = bars_to_arrays(bars)
    f = compute(a)
    n = len(bars)
    X = np.zeros((n, len(COLUMNS)))
    base = np.zeros(n)
    for i in range(n):
        evs = bar_evidence(f, i)
        if evs:
            X[i] = evidence_vector(evs)
            base[i] = math.tanh(sum(e.weight * e.direction * e.strength for e in evs) / 2.5)   # = signals.combine
    ret = np.full(n, np.nan)
    m = n - h
    if m > 0:
        ret[:m] = a["c"][h:] / a["o"][1:m + 1] - 1          # c[i+h] / o[i+1] − 1, válido para i <= n−h−1
    sd = f.ret_sd
    fuerte = np.abs(ret) > k_sigma * np.nan_to_num(sd) * math.sqrt(h)     # etiqueta opcional de movimiento fuerte
    valid = np.isfinite(ret)
    valid[:WARM] = False
    last = int(np.max(np.where(valid)[0])) + 1 if valid.any() else WARM
    return {"X": X, "base": base, "ret": ret, "y": (ret > 0).astype(float), "fuerte": fuerte, "h": h,
            "lo": WARM, "hi": last, "t": a["t"]}


# ----------------------------------------------------------------------------- regresión logística L2 (numpy)

def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -35, 35)))


def fit_logistic(Z: np.ndarray, y: np.ndarray, lam: float, iters: int = 60, tol: float = 1e-8) -> tuple[np.ndarray, float]:
    """Newton (IRLS) con L2 sobre pesos (no sobre el intercepto), con retroceso de paso. Devuelve (w, b)."""
    n, k = Z.shape
    A = np.hstack([Z, np.ones((n, 1))])
    R = np.diag([lam] * k + [1e-8])
    beta = np.zeros(k + 1)
    p0 = min(max(float(np.mean(y)), 1e-3), 1 - 1e-3)
    beta[-1] = math.log(p0 / (1 - p0))

    def loss(b):
        z = A @ b
        return float(np.sum(np.logaddexp(0, z) - y * z) + 0.5 * b @ R @ b)

    cur = loss(beta)
    for _ in range(iters):
        p = _sigmoid(A @ beta)
        g = A.T @ (p - y) + R @ beta
        H = (A * (p * (1 - p))[:, None]).T @ A + R + 1e-9 * np.eye(k + 1)
        try:
            step = np.linalg.solve(H, g)
        except np.linalg.LinAlgError:
            break
        t = 1.0
        while t > 1e-6:
            new = loss(beta - t * step)
            if new <= cur + 1e-12:
                break
            t *= 0.5
        else:
            break
        beta = beta - t * step
        done = abs(cur - new) < tol * (1 + abs(cur))
        cur = new
        if done:
            break
    return beta[:-1], float(beta[-1])


def fit_model(X: np.ndarray, y: np.ndarray, lam: float) -> dict:
    """Estandariza con el entrenamiento y ajusta. El modelo es un dict serializable."""
    mu = X.mean(axis=0)
    sc = X.std(axis=0)
    sc = np.where(sc < 1e-12, 1.0, sc)
    w, b = fit_logistic((X - mu) / sc, y, lam)
    return {"columnas": list(COLUMNS), "media": mu.tolist(), "escala": sc.tolist(), "pesos": w.tolist(),
            "intercepto": b, "lambda": lam}


def predict(model: dict, X: np.ndarray) -> np.ndarray:
    Z = (X - np.asarray(model["media"])) / np.asarray(model["escala"])
    return _sigmoid(Z @ np.asarray(model["pesos"]) + model["intercepto"])


def fit_base_a(score: np.ndarray, y: np.ndarray, lam: float = 1.0) -> float:
    """Calibración de la línea base: p = σ(a·score), 1 parámetro (sin intercepto), Newton 1-D con salvaguarda."""
    a = 0.0
    for _ in range(50):
        p = _sigmoid(a * score)
        g = float(score @ (p - y)) + lam * a
        H = float((score * score) @ (p * (1 - p))) + lam
        step = g / H
        a -= max(-5.0, min(5.0, step))
        if abs(step) < 1e-9:
            break
    return float(a)


def score_learned(evs: list[Evidence], model: dict) -> float:
    """Probabilidad alcista − 0.5, escalada a [−1, 1] (2·(p−0.5)). Mismas columnas que el entrenamiento."""
    x = evidence_vector(evs)[None, :]
    p = float(predict(model, x)[0])
    return max(-1.0, min(1.0, 2.0 * (p - 0.5)))


# ----------------------------------------------------------------------------- purga / embargo / validación

def purged_train_indices(n: int, test_lo: int, test_hi: int, h: int, embargo: int, lo: int = 0,
                         solo_pasado: bool = True) -> np.ndarray:
    """Índices de entrenamiento válidos para el bloque de prueba [test_lo, test_hi).
    Se excluye [test_lo − h, test_hi + embargo): las etiquetas de las h velas previas llegan al bloque de prueba."""
    idx = np.arange(lo, n)
    ok = (idx < test_lo - h)
    if not solo_pasado:
        ok |= idx >= test_hi + embargo
    return idx[ok]


def _grid_trades(p: np.ndarray, ret: np.ndarray, thr: np.ndarray | float, cost: float) -> np.ndarray:
    """Retorno neto por muestra (0 si no opera). Opera si |p−0.5| >= thr; dirección = signo(p−0.5)."""
    act = np.abs(p - 0.5) >= thr
    d = np.where(p >= 0.5, 1.0, -1.0)
    return np.where(act, d * ret - cost, 0.0)


def choose_threshold(p: np.ndarray, ret: np.ndarray, cost: float, min_n: int = 20) -> float:
    """Umbral que maximiza el neto medio por operación con al menos min_n operaciones; si ninguno es rentable → no operar."""
    best, best_mu = 1.0, 0.0
    for thr in THR_GRID:
        act = np.abs(p - 0.5) >= thr
        if act.sum() < min_n:
            continue
        mu = float(_grid_trades(p, ret, thr, cost)[act].mean())
        if mu > best_mu:
            best, best_mu = thr, mu
    return best          # 1.0 => nunca opera (|p−0.5| < 1)


def inner_select(d: dict, lo: int, hi: int, cost: float, lambdas=LAMBDAS, n_inner: int = 3) -> dict:
    """Validación interna temporal en [lo, hi): bloques consecutivos, cada uno entrenado solo con lo anterior (purgado).
    Elige λ por log-loss medio y devuelve las predicciones internas (muestras cada h) para fijar el umbral."""
    X, y, base, ret, h = d["X"], d["y"], d["base"], d["ret"], d["h"]
    edges = np.linspace(lo + 0.4 * (hi - lo), hi, n_inner + 1).astype(int)
    best_lam, best_ll, best_pred = lambdas[-1], np.inf, None
    for lam in lambdas:
        P, PB, YY, RR, ll_tot = [], [], [], [], []
        for k in range(n_inner):
            a, b = edges[k], edges[k + 1]
            tr = purged_train_indices(hi, a, b, h, h, lo)
            if len(tr) < 100:
                continue
            m = fit_model(X[tr], y[tr], lam)
            te = np.arange(a, b, h)                       # muestras no solapadas
            te = te[te < hi]
            p = predict(m, X[te])
            pb = _sigmoid(fit_base_a(base[tr], y[tr]) * base[te])
            P.append(p); PB.append(pb); YY.append(y[te]); RR.append(ret[te])
            ll_tot.append(logloss(p, y[te]))
        if not ll_tot:
            continue
        ll = float(np.mean(ll_tot))
        if ll < best_ll:
            best_lam, best_ll = lam, ll
            best_pred = (np.concatenate(P), np.concatenate(PB), np.concatenate(RR))
    thr = thr_b = 1.0
    if best_pred is not None:
        thr = choose_threshold(best_pred[0], best_pred[2], cost)
        thr_b = choose_threshold(best_pred[1], best_pred[2], cost)
    return {"lambda": best_lam, "umbral": thr, "umbral_base": thr_b, "ll_interno": best_ll}


# ----------------------------------------------------------------------------- métricas

def logloss(p: np.ndarray, y: np.ndarray) -> float:
    p = np.clip(p, _EPS, 1 - _EPS)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def brier(p: np.ndarray, y: np.ndarray) -> float:
    return float(np.mean((p - y) ** 2))


def auc(p: np.ndarray, y: np.ndarray) -> float | None:
    n1, n0 = int(y.sum()), int(len(y) - y.sum())
    if n1 == 0 or n0 == 0:
        return None
    _, inv, cnt = np.unique(p, return_inverse=True, return_counts=True)
    rank = np.cumsum(cnt) - (cnt - 1) / 2.0            # rango medio de cada valor (empates)
    r = rank[inv]
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def deciles(p: np.ndarray, y: np.ndarray, nb: int = 10) -> dict:
    """Curva de calibración (deciles de p) y acierto de dirección por decil de confianza |p−0.5|."""
    out = {"calibracion": [], "acierto_por_decil_confianza": []}
    if len(p) < nb * 3:
        return out
    for q in np.array_split(np.argsort(p), nb):
        out["calibracion"].append({"n": int(len(q)), "p_media": round(float(p[q].mean()), 4), "frec_obs": round(float(y[q].mean()), 4)})
    hit = ((p >= 0.5) == (y > 0.5)).astype(float)
    for q in np.array_split(np.argsort(np.abs(p - 0.5)), nb):
        out["acierto_por_decil_confianza"].append({"n": int(len(q)), "conf_media": round(float(np.abs(p[q] - 0.5).mean()), 4),
                                                   "acierto": round(float(hit[q].mean()), 4)})
    return out


def block_bootstrap_p(x: np.ndarray, block: int = 10, B: int = 2000, seed: int = 1) -> float:
    """p unilateral de H0: media(x) <= 0, remuestreo por bloques móviles de x centrada."""
    n = len(x)
    if n < 2 * block:
        return 1.0
    rng = np.random.default_rng(seed)
    obs = float(x.mean())
    xc = x - obs
    nb = math.ceil(n / block)
    starts = rng.integers(0, n - block + 1, size=(B, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(B, -1)[:, :n]
    boot = xc[idx].mean(axis=1)
    return float((1 + np.sum(boot >= obs)) / (B + 1))


def shift_null_p(p: np.ndarray, thr: np.ndarray, ret: np.ndarray, cost: float, B: int = 500, seed: int = 2) -> float:
    """p unilateral de H0: el predictor no tiene información sobre el retorno. Nula = desplazar circularmente (p, umbral)
    respecto a los retornos (conserva autocorrelación). Estadístico: neto medio por muestra."""
    n = len(p)
    if n < 40:
        return 1.0
    obs = float(_grid_trades(p, ret, thr, cost).mean())
    rng = np.random.default_rng(seed)
    cnt = 0
    for s in rng.integers(max(5, n // 10), n - max(5, n // 10), size=B):
        cnt += float(_grid_trades(np.roll(p, s), ret, np.roll(thr, s), cost).mean()) >= obs
    return float((1 + cnt) / (B + 1))


def trade_stats(net: np.ndarray, act: np.ndarray, ret: np.ndarray, d: np.ndarray, fuerte: np.ndarray) -> dict:
    n = int(act.sum())
    if n == 0:
        return {"n_ops": 0, "neto_medio_bps": 0.0, "neto_total_pct": 0.0, "neto_por_muestra_bps": 0.0}
    g = (d * ret)[act]
    return {"n_ops": n, "acierto_dir": round(float(np.mean(g > 0)), 4), "neto_medio_bps": round(float(net[act].mean()) * 1e4, 3),
            "neto_total_pct": round(float(net.sum()) * 100, 3), "neto_por_muestra_bps": round(float(net.mean()) * 1e4, 3),
            "precision_mov_fuerte": round(float(np.mean(fuerte[act] & (g > 0))), 4)}


def _metrics(p, y, ret, fuerte, thr, cost) -> dict:
    act = np.abs(p - 0.5) >= thr
    d = np.where(p >= 0.5, 1.0, -1.0)
    net = _grid_trades(p, ret, thr, cost)
    out = {"n": int(len(y)), "logloss": round(logloss(p, y), 5), "brier": round(brier(p, y), 5),
           "auc": None if auc(p, y) is None else round(auc(p, y), 4), **deciles(p, y)}
    out["trading"] = trade_stats(net, act, ret, d, fuerte)
    return out


# ----------------------------------------------------------------------------- walk-forward

def walk_forward(d: dict, cost: float, n_folds: int = 6, lambdas=LAMBDAS, seed: int = 0) -> dict:
    X, y, base, ret, h = d["X"], d["y"], d["base"], d["ret"], d["h"]
    lo, hi = d["lo"], d["hi"]
    edges = np.linspace(lo, hi, n_folds + 2).astype(int)        # el primer bloque solo entrena
    rec = {k: [] for k in ("p", "pb", "y", "ret", "fuerte", "thr", "thrb", "fold")}
    folds = []
    for k in range(1, len(edges) - 1):
        a, b = int(edges[k]), int(edges[k + 1])
        tr = purged_train_indices(hi, a, b, h, h, lo)
        if len(tr) < 300:
            continue
        sel = inner_select(d, lo, a - h, cost, lambdas)          # solo datos anteriores a la purga
        m = fit_model(X[tr], y[tr], sel["lambda"])
        a_b = fit_base_a(base[tr], y[tr])
        te = np.arange(a, b, h)
        te = te[te < hi]
        rec["p"].append(predict(m, X[te])); rec["pb"].append(_sigmoid(a_b * base[te]))
        rec["y"].append(y[te]); rec["ret"].append(ret[te]); rec["fuerte"].append(d["fuerte"][te])
        rec["thr"].append(np.full(len(te), sel["umbral"])); rec["thrb"].append(np.full(len(te), sel["umbral_base"]))
        rec["fold"].append(np.full(len(te), k))
        folds.append({"bloque": k, "n_entreno": int(len(tr)), "lambda": sel["lambda"], "umbral": sel["umbral"],
                      "umbral_base": sel["umbral_base"], "a_base": round(a_b, 4), "n_prueba": int(len(te))})
    if not folds:
        return {"bloques": [], "n_oos": 0}
    c = {k: np.concatenate(v) for k, v in rec.items()}
    mm = _metrics(c["p"], c["y"], c["ret"], c["fuerte"], c["thr"], cost)
    mb = _metrics(c["pb"], c["y"], c["ret"], c["fuerte"], c["thrb"], cost)
    # significancia (pareada) sobre las muestras fuera de muestra
    pm, pb = np.clip(c["p"], _EPS, 1 - _EPS), np.clip(c["pb"], _EPS, 1 - _EPS)
    ll_m = -(c["y"] * np.log(pm) + (1 - c["y"]) * np.log(1 - pm))
    ll_b = -(c["y"] * np.log(pb) + (1 - c["y"]) * np.log(1 - pb))
    net_m = _grid_trades(c["p"], c["ret"], c["thr"], cost)
    net_b = _grid_trades(c["pb"], c["ret"], c["thrb"], cost)
    sig = {"p_logloss_vs_base": round(block_bootstrap_p(ll_b - ll_m, seed=seed + 1), 4),
           "p_neto_vs_base": round(block_bootstrap_p(net_m - net_b, seed=seed + 2), 4),
           "p_neto_vs_azar": round(shift_null_p(c["p"], c["thr"], c["ret"], cost, seed=seed + 3), 4)}
    mm["referencia_logloss_azar"] = round(math.log(2), 5)
    return {"bloques": folds, "n_oos": int(len(c["y"])), "modelo": mm, "base": mb, "significancia": sig}


def decide(wf: dict) -> tuple[bool, str]:
    if not wf.get("n_oos"):
        return False, "datos insuficientes para validar fuera de muestra"
    m, b, s = wf["modelo"], wf["base"], wf["significancia"]
    motivos = []
    if not m["logloss"] < b["logloss"]:
        motivos.append(f"log-loss no mejora ({m['logloss']} vs base {b['logloss']})")
    elif s["p_logloss_vs_base"] >= 0.05:
        motivos.append(f"mejora de log-loss no significativa (p={s['p_logloss_vs_base']})")
    mn, bn = m["trading"]["neto_por_muestra_bps"], b["trading"]["neto_por_muestra_bps"]
    if not (mn > bn and mn > 0):
        motivos.append(f"retorno neto no supera a la base ni es positivo ({mn} vs {bn} bps/muestra)")
    elif max(s["p_neto_vs_base"], s["p_neto_vs_azar"]) >= 0.05:
        motivos.append(f"retorno neto no significativo (p_base={s['p_neto_vs_base']}, p_azar={s['p_neto_vs_azar']})")
    return (not motivos), ("supera a la línea base fuera de muestra" if not motivos else "; ".join(motivos))


def learn_horizon(bars: list[Bar], h: int, cost: float, n_folds: int = 6) -> dict:
    """Walk-forward completo + modelo final entrenado con todo el histórico (para uso futuro si 'usar')."""
    d = build_dataset(bars, h)
    if d["hi"] - d["lo"] < 1500:
        return {"usar": False, "motivo": f"muy pocas velas ({len(bars)}); se necesitan >= ~2000", "h": h}
    wf = walk_forward(d, cost, n_folds)
    usar, motivo = decide(wf)
    sel = inner_select(d, d["lo"], d["hi"], cost)
    idx = np.arange(d["lo"], d["hi"])
    model = fit_model(d["X"][idx], d["y"][idx], sel["lambda"])
    model["pesos_originales"] = (np.asarray(model["pesos"]) / np.asarray(model["escala"])).tolist()
    model["umbral"] = sel["umbral"]
    return {"usar": usar, "motivo": motivo, "h": h, "n_velas": len(bars), "modelo": model, "walk_forward": wf}


# ----------------------------------------------------------------------------- CLI

def synthetic_planted(n: int, seed: int = 7, planted: bool = False) -> list[Bar]:
    """SOLO para probar la tubería: paseo aleatorio; con planted=True el flujo agresivo predice el retorno siguiente."""
    rng = np.random.default_rng(seed)
    px, out, nxt, fr = 100_000.0, [], 0.0, []
    for i in range(n):
        o = px
        px *= math.exp(rng.normal(nxt, 0.001))
        v = abs(rng.normal(50, 10)) + 1
        frac = rng.uniform(0.3, 0.7)
        out.append(Bar(1_700_000_000_000 + i * 60_000, o, max(o, px) * 1.0002, min(o, px) * 0.9998, px, v, v * frac, 10))
        fr = (fr + [frac])[-10:]
        nxt = (sum(fr) / len(fr) - 0.5) * 0.004 if planted else 0.0
    return out


def main() -> None:
    from .backtest.__main__ import SETUP
    from .backtest.data import load_klines
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--months", nargs="*", default=[])
    ap.add_argument("--horizons", nargs="*", default=list(SETUP))
    ap.add_argument("--folds", type=int, default=6)
    ap.add_argument("--synthetic", action="store_true", help="paseo aleatorio: solo prueba de la tubería")
    ap.add_argument("--planted", action="store_true", help="con --synthetic: planta una ventaja en el flujo (solo prueba)")
    ap.add_argument("--out", default=str(ROOT / "data" / "weights.json"))
    a = ap.parse_args()
    cfg = Settings()
    cost = 2 * (cfg.fee_bps + cfg.slippage_bps) / 1e4
    fuente = "SINTÉTICO (sin valor)" if a.synthetic else "Binance USD-M klines (data.binance.vision)"
    rep = {"generado": int(time.time() * 1000), "fuente": fuente, "periodo": a.months, "costo_ida_y_vuelta_bps": cost * 1e4,
           "horizontes": {}}
    for hz in a.horizons:
        iv, h = SETUP[hz]
        bars = synthetic_planted(20_000, planted=a.planted) if a.synthetic else load_klines(a.symbol, iv, a.months)
        t0 = time.time()
        r = learn_horizon(bars, h, cost, a.folds)
        r["segundos"] = round(time.time() - t0, 1)
        rep["horizontes"][hz] = r
        print(f"[{hz}] {len(bars)} velas de {iv}; usar={r['usar']} ({r['motivo']}) en {r['segundos']} s", flush=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1))
    print("Pesos:", a.out)


if __name__ == "__main__":
    main()
