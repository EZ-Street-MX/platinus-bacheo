"""Predicción de RANGO (no de dirección): cuantiles del máximo/mínimo futuros y probabilidad de tocar un nivel.

Método (docs/research/rango.md): HAR-RV (reutiliza volmodel) predice la vol por bloque de 5m; el máximo y el mínimo
futuros (log respecto al cierre) se normalizan por sigma_h = sqrt(F*h) y sus cuantiles/supervivencia se toman de la
distribución empírica de la ventana de calibración (posterior al ajuste HAR). Todo causal. Solo numpy.
Horizontes (bloques 5m): 5m=1, 15m=3, 30m=6, 1h=12, 4h=48, 24h=288 bloques de 5m. P(tocar nivel a distancia d sigmas) = S(d) = P(max_norm >= d).
Solo se muestra si data/rangecast.json declara usar=true (range_bt.py) para ese símbolo y horizonte.
"""
from __future__ import annotations

import numpy as np

from . import volmodel as vm

HORIZONS = {"5m": 1, "15m": 3, "30m": 6, "1h": 12, "4h": 48, "24h": 288}
QS = (0.10, 0.50, 0.90)
QC = (0.10, 0.25, 0.50, 0.75, 0.90)   # cuantiles del retorno log de CIERRE futuro (abanico)
GRID = np.round(np.arange(0.1, 4.01, 0.1), 2)
STEP = 12                      # orígenes cada 1 h (menos autocorrelación y coste)
MIN_FIT = 300
RV_MIN = 1e-12                 # RV de bloque <= esto = plano/mantenimiento: log(EPS) = -32 rompe HAR y smear (rango_v3_rv0.md)
LOG_RV_MIN = float(np.log(RV_MIN))
FIT_VERSION = 2                # marca del ajuste en rangecast.json (modelos.FIT_VERSION["rango"]); 1 = sin `limpio` (smear inflado)


def blocks(bars: dict) -> dict:
    """Bloques de 5m (volmodel.block_arrays) + tiempo de inicio de bloque `t` (ms) si hay 't'."""
    out = vm.block_arrays(bars)
    if "t" in bars:
        bid = np.asarray(bars["t"], np.int64) // vm.BLOCK_MS
        u, _, cnt = np.unique(bid, return_index=True, return_counts=True)
        out["t"] = u[cnt == vm.BLOCK] * vm.BLOCK_MS
    return out


def future_extremes(blk: dict, origins: np.ndarray, h: int) -> tuple[np.ndarray, np.ndarray]:
    """(U, D): log(max alto futuro / c_t) >= 0 y -log(min bajo futuro / c_t) >= 0 sobre los bloques t+1..t+h."""
    idx = origins[:, None] + np.arange(1, h + 1)[None, :]
    c0 = blk["c"][origins]
    U = np.log(blk["h"][idx].max(1) / c0)
    D = -np.log(blk["l"][idx].min(1) / c0)
    return np.maximum(U, 0), np.maximum(D, 0)


def valid_origins(blk: dict, h: int, step: int = STEP) -> np.ndarray:
    """Orígenes con features completas (ventana larga) y futuro completo (y contiguo si hay tiempos)."""
    n = len(blk["c"])
    o = np.arange(max(vm.WINDOWS) - 1, n - h, step)
    if "t" in blk and len(o):
        o = o[blk["t"][o + h] - blk["t"][o] == h * vm.BLOCK_MS]
    return o


def dataset(blk: dict, h: int, step: int = STEP) -> dict:
    o = valid_origins(blk, h, step)
    X = vm.har_features(blk["rv"])[o]
    y = vm.fut_mean(blk["rv"], h)[o]
    U, D = future_extremes(blk, o, h)
    R = np.log(blk["c"][o + h] / blk["c"][o])
    base = vm.rolling_mean(blk["rv"], 288)[o]            # baseline: vol histórica 24h
    return {"o": o, "X": X, "y": y, "U": U, "D": D, "R": R, "base": base, "h": h}


def _dist(U: np.ndarray, D: np.ndarray, sig: np.ndarray, R: np.ndarray | None = None) -> dict:
    u, d = U / sig, D / sig
    extra = {"qc": [float(np.quantile(R / sig, q)) for q in QC]} if R is not None else {}
    return {**extra, "q": {"U": [float(np.quantile(u, q)) for q in QS], "D": [float(np.quantile(d, q)) for q in QS]},
            "surv": {"U": [float(np.mean(u >= g)) for g in GRID], "D": [float(np.mean(d >= g)) for g in GRID]}}


def limpio(X: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Filas aptas para el OLS del HAR: sin RV <= RV_MIN en el objetivo ni en las features log (= primer_paso_bt.limpio)."""
    return np.isfinite(y) & (y > RV_MIN) & np.isfinite(X).all(1) & (X[:, 1:] > LOG_RV_MIN).all(1)


def fit(ds: dict, cal_frac: float = 0.25) -> dict | None:
    """HAR en el 75 % inicial (OLS sin filas RV=0, ver `limpio`); distribución normalizada (y la del baseline) en el 25 % final. None si faltan datos."""
    h = ds["h"]
    ok = np.isfinite(ds["X"]).all(1) & np.isfinite(ds["y"]) & np.isfinite(ds["base"]) & (ds["base"] > 0)
    ix = np.where(ok)[0]
    if len(ix) < MIN_FIT:
        return None
    nc = int(len(ix) * cal_frac)
    gap = max(1, int(np.ceil(h / STEP)))                   # el objetivo del último de train no debe tocar calibración
    tr, cal = ix[: len(ix) - nc - gap], ix[len(ix) - nc:]
    reg = tr[limpio(ds["X"][tr], ds["y"][tr])]            # sin filas RV=0 (validado en docs/research/rango_v3_rv0.md)
    m = vm.fit_har(ds["X"][reg], ds["y"][reg])
    F = vm.har_pred(ds["X"][cal], m)
    m.update(_dist(ds["U"][cal], ds["D"][cal], np.sqrt(F * h), ds["R"][cal]))
    m["base"] = _dist(ds["U"][cal], ds["D"][cal], np.sqrt(ds["base"][cal] * h), ds["R"][cal])
    m.update({"h": h, "n_cal": int(len(cal)), "n_train": int(len(tr)), "sigma_unc": float(np.sqrt(np.mean(ds["y"][tr]) * h))})
    return m


def surv(tab: list, d: np.ndarray | float) -> np.ndarray:
    """S(d) interpolada en GRID (d <= 0.1 → extrapola hacia 1; d > 4 → último valor, cota superior)."""
    g = np.concatenate([[0.0], GRID])
    s = np.concatenate([[1.0], np.asarray(tab)])
    return np.interp(d, g, s)


def sigma_now(blk: dict, m: dict) -> float | None:
    """sigma log del horizonte; None si faltan datos o si algún tramo de features es plano (RV <= RV_MIN: mantenimiento,
    mercado congelado). Sin esta guarda sigma colapsa (~1e-7) → abanico nulo y prob. de toque ≈ 0 para cualquier nivel."""
    X = vm.har_features(blk["rv"])[-1:]
    if not np.isfinite(X).all() or (X[0, 1:] <= LOG_RV_MIN).any():
        return None
    s = float(np.sqrt(vm.har_pred(X, m)[0] * m["h"]))
    return s if np.isfinite(s) and s > 0 else None


def predict(m: dict, sigma: float, px: float, levels: dict | None = None, f_cierre: float = 1.0) -> dict:
    """Cuantiles de max/min futuros (precio) y prob. de tocar cada nivel {nombre: precio} antes del horizonte.
    f_cierre (factor conformal de feedback.py, aprendido de la cobertura 10-90 del CIERRE) escala solo el abanico de cierre;
    max/min y toque usan la sigma del modelo (su calibración es la del backtest, no la del factor)."""
    q = m["q"]
    out = {"sigma_pct": sigma * 100, "px": px,
           "max": [px * float(np.exp(sigma * v)) for v in q["U"]],
           "min": [px * float(np.exp(-sigma * v)) for v in q["D"]],
           "n_cal": m.get("n_cal"), "toque": {}}
    if m.get("qc"):
        out["cierre"] = [px * float(np.exp(sigma * f_cierre * v)) for v in m["qc"]]      # precios para QC (10/25/50/75/90)
    for name, L in (levels or {}).items():
        if not L or L <= 0:
            continue
        d = float(np.log(L / px)) / sigma
        tab = m["surv"]["U"] if d >= 0 else m["surv"]["D"]
        out["toque"][name] = {"precio": float(L), "dist_sigma": abs(d), "prob": float(surv(tab, abs(d)))}
    return out


def forecast(bars_1m: dict, model: dict | None, symbol: str, px: float, levels: dict | None = None,
             factores: dict | None = None, now_ms: int | None = None) -> dict | None:
    """Bloque snapshot["rango"]; None si no hay flag válido (usar=true) para el símbolo.
    Solo velas 1m CERRADAS (como semaforo.calcular): con now_ms se quitan las que no han cerrado (t + 60 s > now_ms);
    sin now_ms se asume que la última puede estar en curso y se descarta."""
    if not model or not model.get("datos_reales"):
        return None
    sm = model.get("simbolos", {}).get(symbol)
    if not sm:
        return None
    t = np.asarray(bars_1m.get("t", []), float)
    if len(t):
        n = int(np.searchsorted(t + 60_000, now_ms, "right")) if now_ms is not None else len(t) - 1
        bars_1m = {k: (np.asarray(v)[:n] if np.ndim(v) and len(v) == len(t) else v) for k, v in bars_1m.items()}
    blk = blocks(bars_1m)
    res = {}
    for name in HORIZONS:
        hm = sm.get(name)
        if not hm or not hm.get("usar") or "modelo" not in hm:
            continue
        s = sigma_now(blk, hm["modelo"])
        if s is None or not px or px != px:
            continue
        res[name] = predict(hm["modelo"], s, px, levels, float((factores or {}).get(name, 1.0)))
        if factores and name in factores:
            res[name]["factor_ancho"] = float(factores[name])
    return {"horizontes": res, "generado": model.get("generado"), "calibrado": True} if res else None
