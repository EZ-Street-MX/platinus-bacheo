"""Semáforo de recorrido: ¿hay movimiento para cubrir comisiones en los próximos 15 min? (NO da dirección).
Modelo: docs/research/entrenamiento_corto.md (Objetivo B, feats_B, AUC OOS 0.87-0.92). Coeficientes y calibración en
data/semaforo.json (local, regenerado con `python3 -m btcintel.ml.corto semaforo`) o btcintel/validated/semaforo.json.
Solo velas 1m CERRADAS (se descarta la última, en curso); features causales."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .config import ROOT

MIN_BARS = 1450          # rv1440 / vol_rel necesitan 1 día de velas 1m


def cargar() -> dict | None:
    for p in (ROOT / "data" / "semaforo.json", Path(__file__).parent / "validated" / "semaforo.json"):
        try:
            d = json.loads(p.read_text())
            if isinstance(d, dict) and d.get("simbolos"):
                return d
        except Exception:  # noqa: BLE001
            continue
    return None


def color(p: float, cortes: dict | None = None) -> str:
    c = cortes or {"verde": 0.8, "ambar": 0.5}
    return "verde" if p >= c["verde"] else "ambar" if p >= c["ambar"] else "rojo"


def calcular(a1: dict, cfg: dict | None, symbol: str, now_ms: int | None = None) -> dict | None:
    """a1: arrays 1m (t,o,h,l,c,v,bv) con la última vela posiblemente en curso. None si no hay modelo/datos suficientes."""
    if not cfg:
        return None
    m = (cfg.get("simbolos") or {}).get(symbol) or (cfg.get("simbolos") or {}).get("BTCUSDT")
    if not m or len(a1.get("t", [])) < MIN_BARS + 1:
        return None
    from .ml.corto import feats_B, predict_ridge
    from .ml.train import apply_isotonic, predict_logistic
    b = {k: np.asarray(v, float)[:-1] for k, v in a1.items() if k in ("t", "o", "h", "l", "c", "v", "bv")}   # solo cerradas
    if now_ms is not None and b["t"][-1] + 60_000 > now_ms:
        b = {k: v[:-1] for k, v in b.items()}
    if now_ms is not None and now_ms - (b["t"][-1] + 60_000) > 180_000:
        return None                                   # datos viejos
    X, _ = feats_B(b)
    x = X[-1:]
    if not np.isfinite(x).all():
        return None
    lg = {k: np.asarray(v) for k, v in m["logit"].items()}
    rd = {k: np.asarray(v) for k, v in m["ridge"].items()}
    p = float(apply_isotonic(m["iso"], predict_logistic(lg, x))[0])
    rng = float(np.exp(predict_ridge(rd, x)[0]) * 100)            # mediana del rango 15 m (%), ridge del log-rango
    rng_cal = float(np.interp(p, m["rango_x"], m["rango_y_pct"]))
    oos = m.get("oos") or {}
    return {"color": color(p, cfg.get("cortes")), "prob": round(p, 3), "rango_esp_pct": round(rng_cal, 3), "rango_ridge_pct": round(rng, 3),
            "umbral_pct": cfg.get("umbral_rango_pct"), "horizonte_min": cfg.get("h_min", 15), "n_oos": oos.get("n"), "auc_oos": oos.get("auc"),
            "oos_hasta": oos.get("hasta"), "modelo_fecha": cfg.get("fecha"), "t": int(b["t"][-1] + 60_000)}
