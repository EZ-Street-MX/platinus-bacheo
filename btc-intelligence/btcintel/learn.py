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
      python -m btcintel.learn --from-db data/btcintel.sqlite   (velas + microestructura GRABADAS en vivo, mismo walk-forward)
"""
from __future__ import annotations

import argparse
import json
import bisect
import math
import sqlite3
import time
import zlib
from pathlib import Path

import numpy as np

from .bars import Bar, bars_to_arrays
from .config import ROOT, Settings
from .features import Evidence, bar_evidence, compute
from .book import BinnedBook
from .extras import EXTRA_COLUMNS, K_BASIS, K_DVOL, K_LS_GLOBAL, K_LS_TOP, K_PREM, K_TAKER
from .signals import HORIZON_TF, MICRO_W

CTX_SERIES = (K_LS_GLOBAL, K_LS_TOP, K_TAKER, K_BASIS, K_DVOL, K_PREM)

# Columnas: (detector, kind). Solo los detectores con dirección; la compresión (dir 0) no aporta signo.
COLUMNS: list[str] = [
    "flujo_agresivo|anticipa", "flujo_agresivo|confirma", "volumen_anormal|confirma", "absorcion|anticipa",
    "divergencia_cvd|anticipa", "ruptura|confirma", "trampa|anticipa", "tendencia|confirma", "rsi_extremo|contexto",
]
_COL_IDX = {c: j for j, c in enumerate(COLUMNS)}
# Columnas de microestructura (solo aprendibles de lo grabado en vivo; ver market.py). La columna existe para un horizonte
# solo si su peso en MICRO_W es > 0 (con peso 0 el motor en vivo no genera esa evidencia: evita sesgo entrenamiento/uso).
MICRO_COLUMNS: dict[str, str] = {"desequilibrio_libro|anticipa": "book", "cascada_liquidaciones|confirma": "liq",
                                 "liquidaciones|confirma": "liq", "open_interest|contexto": "oi", "funding_extremo|contexto": "fund"}
WEIGHTS_PATH = ROOT / "data" / "weights.json"
WARM = 400
LAMBDAS = (0.1, 1.0, 10.0, 100.0, 1000.0, 10000.0)      # fuerza L2 (sobre pesos estandarizados, suma de log-verosimilitud)
THR_GRID = (0.01, 0.02, 0.03, 0.05, 0.08, 0.12)         # umbral sobre |p − 0.5|
_EPS = 1e-6


# ----------------------------------------------------------------------------- características

def columns_for(horizon: str | None) -> list[str]:
    """COLUMNS (+ columnas de microestructura con peso > 0 en el horizonte vivo `horizon`)."""
    if horizon is None:
        return list(COLUMNS)
    return COLUMNS + [c for c, k in MICRO_COLUMNS.items() if MICRO_W[horizon][k] > 0]


def evidence_vector(evs: list[Evidence], columns: list[str] | None = None) -> np.ndarray:
    """Vector d·s por columna (detector|kind). Evidencias sin dirección o desconocidas se ignoran."""
    idx = _COL_IDX if columns is None else {c: j for j, c in enumerate(columns)}
    x = np.zeros(len(idx))
    for e in evs:
        j = idx.get(f"{e.key}|{e.kind}")
        if j is not None and e.direction:
            x[j] += e.direction * e.strength
    return x


def build_dataset(bars: list[Bar], h: int, k_sigma: float = 1.5, extra: list[list[Evidence]] | None = None,
                  columns: list[str] | None = None) -> dict:
    """Matriz causal: la fila i usa solo velas <= i. Etiqueta: retorno de la apertura i+1 al cierre i+h.
    `extra[i]` = evidencias de microestructura (ya con su peso vivo) calculadas SOLO con datos con timestamp <= cierre de i."""
    a = bars_to_arrays(bars)
    f = compute(a)
    n = len(bars)
    X = np.zeros((n, len(columns or COLUMNS)))
    base = np.zeros(n)
    for i in range(n):
        evs = bar_evidence(f, i) + (extra[i] if extra else [])
        if evs:
            X[i] = evidence_vector(evs, columns)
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


def fit_model(X: np.ndarray, y: np.ndarray, lam: float, columns: list[str] | None = None) -> dict:
    """Estandariza con el entrenamiento y ajusta. El modelo es un dict serializable."""
    mu = X.mean(axis=0)
    sc = X.std(axis=0)
    sc = np.where(sc < 1e-12, 1.0, sc)
    w, b = fit_logistic((X - mu) / sc, y, lam)
    return {"columnas": list(columns or COLUMNS), "media": mu.tolist(), "escala": sc.tolist(), "pesos": w.tolist(),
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
    x = evidence_vector(evs, model.get("columnas"))[None, :]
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


def learn_horizon(bars: list[Bar], h: int, cost: float, n_folds: int = 6, extra: list[list[Evidence]] | None = None,
                  columns: list[str] | None = None, d: dict | None = None) -> dict:
    """Walk-forward completo + modelo final entrenado con todo el histórico (para uso futuro si 'usar').
    `d`: dataset ya construido (p. ej. con microestructura desde la base grabada)."""
    d = d or build_dataset(bars, h, extra=extra, columns=columns)
    if d["hi"] - d["lo"] < 1500:
        return {"usar": False, "motivo": f"muy pocas velas ({len(bars)}); se necesitan >= ~2000", "h": h}
    wf = walk_forward(d, cost, n_folds)
    usar, motivo = decide(wf)
    sel = inner_select(d, d["lo"], d["hi"], cost)
    idx = np.arange(d["lo"], d["hi"])
    model = fit_model(d["X"][idx], d["y"][idx], sel["lambda"], columns)
    model["pesos_originales"] = (np.asarray(model["pesos"]) / np.asarray(model["escala"])).tolist()
    model["umbral"] = sel["umbral"]
    return {"usar": usar, "motivo": motivo, "h": h, "n_velas": len(bars), "modelo": model, "walk_forward": wf}


# ----------------------------------------------------------------------------- uso en vivo (protegido)

def load_learned(path: Path | None = None) -> dict:
    try:
        j = json.loads(Path(path or WEIGHTS_PATH).read_text())
        return j if isinstance(j, dict) else {}
    except (OSError, ValueError):
        return {}


def learned_model_for(weights: dict | None, horizon: str, source: str) -> dict | None:
    """Modelo aprendido SOLO si: fuente en vivo real (no sim), pesos entrenados con datos reales y el horizonte pasó la
    validación fuera de muestra ("usar" es exactamente True). En cualquier otro caso None => reglas."""
    if source != "real" or not weights or weights.get("datos_reales") is not True:
        return None
    r = (weights.get("horizontes") or {}).get(horizon)
    if not isinstance(r, dict) or r.get("usar") is not True or not r.get("modelo"):
        return None
    return r["modelo"]


# ----------------------------------------------------------------------------- reconstrucción causal desde la grabación

def _book_from_snap(mid: float, bids_z: bytes, asks_z: bytes):
    from .book import OrderBook
    bk = OrderBook()
    bk.bids = {float(p): float(q) for p, q in json.loads(zlib.decompress(bids_z))}
    bk.asks = {float(p): float(q) for p, q in json.loads(zlib.decompress(asks_z))}
    bk.synced = True
    return bk


def micro_evidence_at(hz: str, T: int, price: float, ref_price: float, book, liqs: list[dict], oi: list[tuple[int, float]],
                      funding: float | None, cascade_usd: float, xs: dict | None = None, xflow: list | None = None) -> list[Evidence]:
    """Misma composición que Engine.tick (engine.py) para libro/liquidaciones/OI/funding, con datos <= T.
    No se reconstruyen muros ni operaciones grandes (necesitan estado del rastreador); la línea base lo refleja."""
    from . import market as mk
    w = MICRO_W[hz]
    win = {"30s": 30_000, "1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}[hz] * 2
    out: list[Evidence] = []
    if book is not None:
        out += mk.book_evidence(book, w["book"])
    out += mk.liquidation_evidence(liqs, T, max(win, 60_000), cascade_usd * (1 if hz in ("30s", "1m") else 2), w["liq"])
    out += mk.oi_evidence(oi, price / ref_price - 1, T, max(win, 300_000), w["oi"])
    out += mk.funding_evidence(funding, w["fund"])
    if xs is not None:   # contexto adicional (extras.py): peso VIVO (0 hoy) => columna aprendible, sin efecto en la línea base
        from . import extras as ex
        out += ex.with_live_weights(ex.candidate_evidence(xs, xflow or [], T, max(win, 300_000)), w, False)
    return out


def _longest_run(bars: list[Bar]) -> list[Bar]:
    """Mayor tramo contiguo de velas con operaciones (velas sin operaciones = hueco/corte de la grabación)."""
    best = (0, 0)
    a = None
    for i, b in enumerate(bars + [None]):
        if b is not None and b.n > 0:
            a = i if a is None else a
        elif a is not None:
            best = max(best, (i - a, a))
            a = None
    return bars[best[1]:best[1] + best[0]]


def db_bars(con: sqlite3.Connection, tf_ms: int) -> list[Bar]:
    """Velas completas reconstruidas de `trades` en orden de llegada (rowid), igual que BarSeries en vivo."""
    from .bars import BarSeries
    s = BarSeries(tf_ms, maxlen=10**9)
    for t, px, q, sell in con.execute("SELECT t, price, qty, sell FROM trades ORDER BY rowid"):
        s.add_trade(int(t), px, q, bool(sell))
    return list(s.bars)[:-1]              # la última vela puede estar incompleta


def load_ctx(con: sqlite3.Connection) -> tuple[dict | None, list]:
    """Series de contexto grabadas (tabla ctx) en el mismo formato que usa el motor. (None, []) si no hay datos."""
    from . import extras as ex
    try:
        rows = con.execute("SELECT k, t, v FROM ctx ORDER BY t").fetchall()
    except sqlite3.OperationalError:     # base anterior a la tabla ctx
        return None, []
    if not rows:
        return None, []
    xs: dict[str, list] = {k: [] for k in CTX_SERIES}
    fl: dict[int, dict[str, float]] = {}
    for k, t, v in rows:
        if k in xs:
            xs[k].append((int(t), float(v)))
        elif k in ex.K_FLOW:
            fl.setdefault(int(t), {})[k] = float(v)
    flow = [(t, d.get(ex.K_FLOW[0], 0.0), d.get(ex.K_FLOW[1], 0.0), d.get(ex.K_FLOW[2], 0.0), d.get(ex.K_FLOW[3], 0.0))
            for t, d in sorted(fl.items())]
    return xs, flow


def build_db_dataset(con: sqlite3.Connection, hz: str, h: int, bars: list[Bar] | None = None) -> dict:
    """Dataset causal (velas + microestructura) de una base grabada. Fila i usa solo datos con t <= cierre de la vela i."""
    tf = HORIZON_TF[hz]
    bars = _longest_run(db_bars(con, tf) if bars is None else bars)
    cols = columns_for(hz)
    xs, xflow = load_ctx(con)
    if xs is not None:
        cols = cols + [c for c in EXTRA_COLUMNS if c not in cols]
    try:
        use_bins = bool(con.execute("SELECT 1 FROM book_bins LIMIT 1").fetchone())
    except sqlite3.OperationalError:     # base anterior a book_bins
        use_bins = False
    cascade = Settings().liq_cascade_usd
    liqs = con.execute("SELECT t, side, usd FROM liquidations ORDER BY t").fetchall()
    l_t = [r[0] for r in liqs]
    l_d = [{"t": r[0], "side": r[1], "usd": r[2]} for r in liqs]
    oi = [(r[0], r[1]) for r in con.execute("SELECT t, oi FROM oi ORDER BY t")]
    o_t = [r[0] for r in oi]
    fu = con.execute("SELECT t, rate FROM funding ORDER BY t").fetchall()
    f_t = [r[0] for r in fu]
    win = {"5m": 300_000, "15m": 900_000, "1h": 3_600_000}[hz] * 2
    ends = [b.t + tf for b in bars]
    extra: list[list[Evidence]] = []
    for i, b in enumerate(bars):
        T = ends[i]
        bk = None
        if use_bins:   # libro agregado por bins: idéntico al que ve el motor en vivo (sin recortar a 200 niveles)
            r = con.execute("SELECT t, mid, bin_frac, bids, asks FROM book_bins WHERE t<=? ORDER BY t DESC LIMIT 1", (T,)).fetchone()
            if r and T - r[0] <= 30_000 and r[1] == r[1]:
                bk = BinnedBook(r[1], json.loads(zlib.decompress(r[3])), json.loads(zlib.decompress(r[4])), r[2])
        else:
            r = con.execute("SELECT t, mid, bids, asks FROM book_snap WHERE t<=? ORDER BY t DESC LIMIT 1", (T,)).fetchone()
            if r and T - r[0] <= 30_000 and r[1] == r[1]:
                bk = _book_from_snap(r[1], r[2], r[3])
        k = bisect.bisect_right(ends, T - win) - 1                    # último cierre de vela <= T - win
        ref = bars[k].c if k >= 0 else b.c
        lw = max(win, 60_000)
        la, lb = bisect.bisect_left(l_t, T - lw), bisect.bisect_right(l_t, T)
        ob = bisect.bisect_right(o_t, T)
        fb = bisect.bisect_right(f_t, T)
        extra.append(micro_evidence_at(hz, T, b.c, ref, bk, l_d[la:lb], oi[max(0, ob - 2000):ob],
                                       fu[fb - 1][1] if fb else None, cascade, xs, xflow))
    d = build_dataset(bars, h, extra=extra, columns=cols)
    d["columns"] = cols
    d["bars"] = bars
    return d


def _db_real(con: sqlite3.Connection) -> bool:
    r = con.execute("SELECT v FROM meta WHERE k='source'").fetchone()
    return bool(r) and r[0] == "binance"


def learn_from_db(db_path: str | Path, horizons: list[str], cost: float, n_folds: int = 6, min_days: float = 14.0) -> dict:
    """Informe por horizonte con el mismo walk-forward (learn_horizon). Solo bases con fuente real ('binance')."""
    from .backtest.__main__ import SETUP
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rep = {"generado": int(time.time() * 1000), "fuente": "grabación en vivo (SQLite) de Binance", "datos_reales": _db_real(con),
               "origen": "db", "costo_ida_y_vuelta_bps": cost * 1e4, "horizontes": {}}
        if not rep["datos_reales"]:
            rep["error"] = "la base no es de fuente real ('binance'); no se aprende de datos sintéticos"
            return rep
        for hz in horizons:
            _, h = SETUP[hz]
            bars = _longest_run(db_bars(con, HORIZON_TF[hz]))
            dias = len(bars) * HORIZON_TF[hz] / 86_400_000
            if dias < min_days:
                rep["horizontes"][hz] = {"usar": False, "h": h, "dias_contiguos": round(dias, 2),
                                         "motivo": f"datos insuficientes ({dias:.1f} d contiguos < {min_days:g}): graba {math.ceil(min_days - dias)} días más"}
                continue
            d = build_db_dataset(con, hz, h, bars)
            r = learn_horizon(d["bars"], h, cost, n_folds, columns=d["columns"], d=d)
            r["dias_contiguos"] = round(dias, 2)
            r["columnas"] = d["columns"]
            rep["horizontes"][hz] = r
        return rep
    finally:
        con.close()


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
    ap.add_argument("--out", default=str(WEIGHTS_PATH))
    ap.add_argument("--from-db", default=None, metavar="SQLITE", help="aprende de lo grabado en vivo (velas + microestructura)")
    ap.add_argument("--min-days", type=float, default=14.0, help="con --from-db: días contiguos mínimos de grabación")
    a = ap.parse_args()
    cfg = Settings()
    cost = 2 * (cfg.fee_bps + cfg.slippage_bps) / 1e4
    if a.from_db:
        rep = learn_from_db(a.from_db, [h for h in a.horizons if h in SETUP], cost, a.folds, a.min_days)
        if rep.get("error"):
            raise SystemExit(rep["error"])
        for hz, r in rep["horizontes"].items():
            print(f"[{hz}] usar={r['usar']} ({r['motivo']})", flush=True)
        if all(r.get("modelo") is None for r in rep["horizontes"].values()):
            raise SystemExit("Sin modelos entrenados; no se escribe nada.")
        out = Path(a.out)
        prev = load_learned(out)               # se conservan los horizontes no reentrenados; solo se reemplazan los nuevos
        if prev.get("datos_reales") is True:
            rep["horizontes"] = {**prev.get("horizontes", {}), **{k: v for k, v in rep["horizontes"].items() if v.get("modelo")}}
        else:
            rep["horizontes"] = {k: v for k, v in rep["horizontes"].items() if v.get("modelo")}
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rep, ensure_ascii=False, indent=1))
        print("Pesos:", out)
        return
    fuente = "SINTÉTICO (sin valor)" if a.synthetic else "Binance USD-M klines (data.binance.vision)"
    rep = {"generado": int(time.time() * 1000), "fuente": fuente, "datos_reales": not a.synthetic, "periodo": a.months, "costo_ida_y_vuelta_bps": cost * 1e4,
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
