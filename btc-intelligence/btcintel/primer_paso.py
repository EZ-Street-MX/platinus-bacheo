"""Probabilidad CALIBRADA de primer paso: ¿toca el objetivo (tp) antes que el stop dentro del horizonte? (NO da dirección).

Método y validación: docs/research/primer_paso.md (`btcintel/research/primer_paso_bt.py`). Distancias en unidades de
sigma_H = sigma del HAR de `rangecast` para el MISMO horizonte (log-precio). La probabilidad sale de la tabla empírica
(frecuencias reales por par k_tp × k_stop, BTC/ETH, entrenada hasta el inicio del holdout) en btcintel/validated/primer_paso.json;
entre nodos se interpola el residuo respecto a la fórmula teórica de barrera doble (Brown sin deriva). Fuera de la rejilla
validada (v2: 0.2-4 sigma_H), sin tabla o con calibración >= 2 pp (dev walk-forward Y holdout, por celda): prob=None (no se inventa).
Tabla v2: la fuente de cada celda tercil-sigma × 4 h (a1 marginal o g estratificada) se eligió SOLO con dev; para g el holdout
2025-12..2026-11 no es independiente (`holdout_independiente`). En vivo el sigma es el de `har` (har_final), no el walk-forward
con el que se calibró (ratio medido 1.001). Función pura; solo numpy.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

TABLA = Path(__file__).parent / "validated" / "primer_paso.json"
MAX_ERR_PP = 2.0          # v2 (2026-12-09): criterio por celda < 2 pp (v1: 3 pp)
MAX_RESPALDO_PP = 4.0     # respaldo marginal (sin hora): se muestra si su error medido en la celda es <= 4 pp
_CACHE: dict = {}


def p_barrera(a: float, b: float, var_t: float = 1.0, n_terms: int = 400) -> float:
    """P(Brown sin deriva toca +a antes que -b, dentro de varianza total var_t). a, b > 0 en las mismas unidades que sqrt(var_t)."""
    if a <= 0 or b <= 0 or var_t <= 0:
        raise ValueError("a, b y var_t deben ser > 0")
    L = a + b
    n = np.arange(1, n_terms + 1)
    s = (2 * (-1.0) ** (n + 1) / (n * math.pi)) * np.sin(n * math.pi * b / L) * np.exp(-(n * math.pi / L) ** 2 * var_t / 2)
    return float(min(1.0, max(0.0, b / L - s.sum())))


@lru_cache(maxsize=8)
def _teorica(kgrid: tuple) -> np.ndarray:
    """Fórmula teórica en los nodos de la rejilla (cacheada: 81 nodos × 400 términos por llamada pesaban en el tick)."""
    return np.array([[p_barrera(a, b) for b in kgrid] for a in kgrid])


def _interp_tabla(tab, kgrid, ka: float, kb: float) -> float:
    """Bilineal en (log k_tp, log k_stop) del residuo tabla - teórico; se suma el teórico en el punto. None fuera de rejilla."""
    g = np.log(np.asarray(kgrid, float))
    x, y = math.log(ka), math.log(kb)
    if not (g[0] - 1e-9 <= x <= g[-1] + 1e-9 and g[0] - 1e-9 <= y <= g[-1] + 1e-9):
        return None
    tab = np.asarray(tab, float)
    res = tab - _teorica(tuple(float(k) for k in kgrid))
    i = int(np.clip(np.searchsorted(g, x) - 1, 0, len(g) - 2))
    j = int(np.clip(np.searchsorted(g, y) - 1, 0, len(g) - 2))
    u = (x - g[i]) / (g[i + 1] - g[i])
    v = (y - g[j]) / (g[j + 1] - g[j])
    r = (1 - u) * (1 - v) * res[i, j] + u * (1 - v) * res[i + 1, j] + (1 - u) * v * res[i, j + 1] + u * v * res[i + 1, j + 1]
    return float(min(1.0, max(0.0, p_barrera(ka, kb) + r)))


def cargar(path: Path | None = None) -> dict | None:
    """Sin `path`: data/primer_paso.json (autotrain) solo si su fit_version es la actual y no es más viejo que el validado; si no,
    btcintel/validated/primer_paso.json (btcintel/modelos.py). Con `path`: ese archivo tal cual."""
    if path is None:
        if "auto" not in _CACHE:
            try:
                from .modelos import elegir
                _CACHE["auto"] = elegir("primer_paso")[0]
            except Exception:  # noqa: BLE001
                _CACHE["auto"] = None
        return _CACHE["auto"]
    p = Path(path)
    if p not in _CACHE:
        try:
            _CACHE[p] = json.loads(p.read_text())
        except Exception:  # noqa: BLE001
            _CACHE[p] = None
    return _CACHE[p]


def _err_bin(fiab: dict, p: float) -> float | None:
    b = f"{min(int(p * 10), 9) / 10:.1f}-{(min(int(p * 10), 9) + 1) / 10:.1f}"
    for r in fiab.get("bins", []):
        if r["bin"] == b:
            return round(100 * abs(r["p_media"] - r["freq"]), 2)
    return None


def _err_marginal_celda(c: dict | None, hm: dict, ci: int) -> float | None:
    """Error MEDIDO de la tabla marginal en la celda ci: max(dev, holdout) (bins n >= 200); None si no se midió."""
    if c and c.get("err_marginal_dev_pp") is not None and c.get("err_marginal_holdout_pp") is not None:
        return max(c["err_marginal_dev_pp"], c["err_marginal_holdout_pp"])
    lst = hm.get("err_marginal_celdas_holdout_pp")       # tabla de autotrain: solo holdout
    return float(lst[ci]) if lst and ci < len(lst) else None


def _respaldo_marginal(out: dict, p: float, n_hist: int, em: float | None, fuente: str, est: str, motivo: str) -> dict:
    """La celda de la hora no se puede calibrar: usa la marginal (sin ajuste por hora) con SU error medido en la celda; > MAX_RESPALDO_PP -> None."""
    if em is None or em > MAX_RESPALDO_PP:
        return {**out, "motivo": f"{motivo}; respaldo marginal: error medido {em} pp > {MAX_RESPALDO_PP}" if em is not None
                else f"{motivo}; sin error marginal medido en la celda"}
    return {**out, "prob": round(p, 3), "n_hist": n_hist, "calibracion_error_pp": round(float(em), 2), "aprox": True,
            "holdout_independiente": True, "fuente": "marginal (sin ajuste por hora)", "fuente_tabla": fuente + f"; celda {est}"}


def sigma_horizonte(bars_1m: dict, horizonte_min: int, simbolo: str = "BTCUSDT", tabla: dict | None = None) -> float | None:
    """sigma log del horizonte con el HAR guardado en la tabla (el MISMO usado al calibrar; sin factor conformal).
    bars_1m: arrays t, h, l, c de velas 1m CERRADAS (>= 1 día + 5 min). None si no hay modelo o features inválidas.
    No usar rangecast.sigma_now: su modelo 15m validado (2026-12-09) tiene smear 20.9 por bloques de RV = 0 (sigma ~4x)."""
    from . import rangecast as rc
    from . import volmodel as vm
    tab = tabla if tabla is not None else cargar()
    m = (((tab or {}).get("simbolos") or {}).get(simbolo) or {}).get("har", {}).get(str(int(horizonte_min)))
    if not m:
        return None
    blk = rc.blocks({k: np.asarray(bars_1m[k], float) for k in ("t", "h", "l", "c")})
    if len(blk["rv"]) < max(vm.WINDOWS):
        return None
    X = vm.har_features(blk["rv"])[-1:]
    if not np.isfinite(X).all() or (X[0, 1:] <= math.log(1e-12)).any():
        return None
    return float(np.sqrt(vm.har_pred(X, m)[0] * m["h"]))


def prob_tp_antes_stop(precio: float, tp: float, stop: float, lado: str, sigma: float | None = None,
                       horizonte_min: int = 60, rango_pronosticado: float | None = None, simbolo: str = "BTCUSDT",
                       hora_utc: int | None = None, tabla: dict | None = None) -> dict:
    """P(el precio toca `tp` antes que `stop` en <= horizonte_min minutos), calibrada fuera de muestra.

    sigma: sigma log del horizonte de `sigma_horizonte` (HAR de la tabla, sin factor conformal). Otra sigma = no calibrada.
    rango_pronosticado: no validado como entrada (otro pronosticador) -> prob=None si no viene sigma.
    hora_utc: si se da, se usa la celda tercil-sigma × bloque 4 h (fuente a1 o g elegida en dev, confirmada < 2 pp en holdout);
    celda sin calibración -> respaldo marginal con su error medido (`aprox`), None si > 4 pp. Sin hora_utc: tabla marginal (dev y holdout < 2 pp).
    Devuelve {prob, n_hist, calibracion_error_pp, fuente, ...}; prob=None con `motivo` si no hay calibración válida.
    """
    out = {"prob": None, "n_hist": 0, "calibracion_error_pp": None, "fuente": "primer_paso", "horizonte_min": horizonte_min}
    lado = (lado or "").lower()
    if lado not in ("long", "short"):
        return {**out, "motivo": "lado debe ser 'long' o 'short'"}
    if not (precio and tp and stop) or min(precio, tp, stop) <= 0:
        return {**out, "motivo": "precios inválidos"}
    if (lado == "long" and not stop < precio < tp) or (lado == "short" and not tp < precio < stop):
        return {**out, "motivo": "tp y stop deben estar a lados opuestos del precio según el lado"}
    if sigma is None or not sigma > 0:
        why = "rango_pronosticado no está validado como entrada; pase sigma de rangecast" if rango_pronosticado else "falta sigma"
        return {**out, "motivo": why}
    tab = tabla if tabla is not None else cargar()
    if not tab:
        return {**out, "motivo": "sin tabla calibrada (btcintel/validated/primer_paso.json)"}
    sm = (tab.get("simbolos") or {}).get(simbolo)
    hm = (sm or {}).get("H", {}).get(str(int(horizonte_min)))
    if not hm:
        return {**out, "motivo": f"sin calibración para {simbolo} a {horizonte_min} min (válidos: {tab.get('horizontes_min')})"}
    ka = abs(math.log(tp / precio)) / sigma
    kb = abs(math.log(stop / precio)) / sigma
    out.update({"k_tp": round(ka, 3), "k_stop": round(kb, 3), "p_teorica": round(p_barrera(ka, kb), 4)})
    p = _interp_tabla(hm["p"], tab["k_grid"], ka, kb)
    if p is None:
        return {**out, "motivo": f"distancias fuera de la rejilla validada {tab['k_grid'][0]}-{tab['k_grid'][-1]} sigma"}
    fuente = f"tabla empírica {simbolo} H={horizonte_min}m entrenada hasta {tab.get('entrenado_hasta')}, holdout {tab.get('holdout')}"
    n_hist = int(hm["n_origenes"])
    g = hm.get("g") or {}
    if hora_utc is not None and g.get("log_sigma_cortes") is not None:
        ter = int(np.searchsorted(g["log_sigma_cortes"], math.log(sigma)))
        hb = int(hora_utc) % 24 // 4
        est = f"tercil_sigma={ter} hora={hb * 4}-{hb * 4 + 4} UTC"
        cel = hm.get("celdas")
        if cel:                                            # v2: fuente por celda elegida en dev, confirmada en holdout
            c = cel[ter * 6 + hb]
            eg = max(c["err_dev_pp"], c["err_holdout_pp"]) if c.get("fuente") in ("a1", "g") else None
            if eg is None or eg >= MAX_ERR_PP:
                em = _err_marginal_celda(c, hm, ter * 6 + hb)
                mot = c.get("motivo") if eg is None else f"{eg} pp >= {MAX_ERR_PP}"
                return _respaldo_marginal(out, p, n_hist, em, fuente, est, f"celda {est} sin calibración < {MAX_ERR_PP} pp: {mot}")
            pc = _interp_tabla(g["p"][ter * 6 + hb], tab["k_grid"], ka, kb) if c["fuente"] == "g" else p
            return {**out, "prob": round(pc, 3), "n_hist": int(g.get("n_min_celda", 0)) if c["fuente"] == "g" else n_hist,
                    "calibracion_error_pp": eg, "holdout_independiente": bool(c.get("holdout_independiente", True)),
                    "fuente": fuente + f"; celda {est} ({c['fuente']})"}
    if hm["fiab_holdout"]["max_err_pp"] >= MAX_ERR_PP or (hm.get("fiab_dev") or {}).get("max_err_pp", 0) >= MAX_ERR_PP:
        return {**out, "motivo": f"calibración holdout {hm['fiab_holdout']['max_err_pp']} pp / dev "
                                 f"{(hm.get('fiab_dev') or {}).get('max_err_pp')} pp >= {MAX_ERR_PP}"}
    err = _err_bin(hm["fiab_holdout"], p)
    err = err if err is not None else hm["fiab_holdout"]["max_err_pp"]
    if hora_utc is not None and g.get("log_sigma_cortes") is not None:   # tabla sin celdas (autotrain / v1): estratos marginales
        if g.get("usar") and g.get("p") and g.get("err_estratos_holdout_pp"):
            pg = _interp_tabla(g["p"][ter * 6 + hb], tab["k_grid"], ka, kb)
            eg = max(g["err_estratos_holdout_pp"][f"tercil_sigma_{ter}"], g["err_estratos_holdout_pp"][f"hora4h_{hb}"])
            if eg < MAX_ERR_PP:
                return {**out, "prob": round(pg, 3), "n_hist": int(g.get("n_min_celda", 0)), "calibracion_error_pp": eg,
                        "holdout_independiente": False, "fuente": fuente + f"; estrato {est}"}
        ee = hm.get("err_estratos_holdout_pp") or {}
        ea = max(ee.get(f"tercil_sigma_{ter}", 99.0), ee.get(f"hora4h_{hb}", 99.0))
        if ea >= MAX_ERR_PP:
            return _respaldo_marginal(out, p, n_hist, _err_marginal_celda(None, hm, ter * 6 + hb), fuente, est,
                                      f"en este estrato ({est}) la calibración holdout es {ea} pp")
        err = max(err, ea)
    return {**out, "prob": round(p, 3), "n_hist": n_hist, "calibracion_error_pp": err, "fuente": fuente}
