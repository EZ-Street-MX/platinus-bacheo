"""Preferencias del usuario (estilo de operación y frecuencia). Se guardan en data/prefs.json; solo valores de listas
cerradas (sin claves ni texto libre). El Advisor las lee en cada actualización."""
from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULT = {"estilo": "swing", "frecuencia": "normal", "riesgo_pct": 1.0}

# Por estilo: pesos del compuesto, señal de la que sale el stop (y respaldo), distancia mínima del stop en ATR de esa
# señal, múltiplos de R, tiempo máximo y tendencias superiores que bloquean.
STYLES = {
    "scalp": {"label": "Rápida (<0.3 %)", "weights": (("1m", 0.25), ("5m", 0.45), ("15m", 0.30)),
              "stop_hz": ("5m", "15m"), "min_atr": 1.0, "r": (1.2, 2.0), "max_hold_ms": 30 * 60_000,
              "block": ("15m",), "chase_hz": "5m"},
    "intradia": {"label": "Normal (0.3–1 %)", "weights": (("5m", 0.35), ("15m", 0.40), ("1h", 0.25)),
                 "stop_hz": ("15m", "5m"), "min_atr": 1.0, "r": (1.5, 2.5), "max_hold_ms": 90 * 60_000,
                 "block": ("15m", "1h"), "chase_hz": "5m"},
    # Larga: objetivos adaptativos (mín. max(4 x costos, 0.6 x ATR)) hasta 5 % del precio (horas a días). Señales 1h/4h/1d; el stop sale de la señal 4h (ATR de velas de 1 h).
    "swing": {"label": "Larga (horas a días, hasta 5 %)", "weights": (("1h", 0.25), ("4h", 0.45), ("1d", 0.30)),
              "stop_hz": ("4h", "1h"), "min_atr": 2.0, "r": (1.5, 3.0), "max_hold_ms": 3 * 86_400_000,
              "min_hold_ms": 3_600_000, "cooldown_ms": 3_600_000, "block": ("4h", "1d"), "chase_hz": "1h",
              "tp1_adaptativo": True, "tp2_max_pct": 5.0},
}
# Por frecuencia: umbral de entrada, umbral de vigilar, relación beneficio/riesgo mínima (neta de comisiones).
FREQS = {
    "conservador": {"label": "Pocas y seguras", "enter": 0.35, "watch": 0.20, "rr_min": 1.5},
    "normal": {"label": "Normal", "enter": 0.28, "watch": 0.16, "rr_min": 1.3},
    "activo": {"label": "Muchas", "enter": 0.22, "watch": 0.12, "rr_min": 1.2},
}


def style_params(estilo: str) -> dict:
    s = dict(STYLES.get(estilo, STYLES["intradia"]))
    mh = s["max_hold_ms"]
    s.setdefault("min_hold_ms", mh // 30)         # proporcional al tiempo máximo (intradía: 3 min)
    s.setdefault("cooldown_ms", mh // 45)         # intradía: 2 min
    return s


def freq_params(frecuencia: str) -> dict:
    return FREQS.get(frecuencia, FREQS["normal"])


def validate(d) -> dict:
    """Devuelve las preferencias limpias o lanza ValueError. Solo se aceptan las claves y valores conocidos."""
    if not isinstance(d, dict):
        raise ValueError("se esperaba un objeto JSON")
    extra = set(d) - set(DEFAULT)
    if extra:
        raise ValueError(f"claves no permitidas: {sorted(extra)}")
    out = dict(DEFAULT)
    if "estilo" in d:
        if d["estilo"] not in STYLES:
            raise ValueError(f"estilo debe ser uno de {list(STYLES)}")
        out["estilo"] = d["estilo"]
    if "frecuencia" in d:
        if d["frecuencia"] not in FREQS:
            raise ValueError(f"frecuencia debe ser una de {list(FREQS)}")
        out["frecuencia"] = d["frecuencia"]
    if "riesgo_pct" in d:
        r = d["riesgo_pct"]
        if isinstance(r, bool) or not isinstance(r, (int, float)) or not (0.25 <= r <= 2):
            raise ValueError("riesgo_pct debe ser un número entre 0.25 y 2")
        out["riesgo_pct"] = float(r)
    return out


def load(path: Path | None) -> dict:
    if path is None:
        return dict(DEFAULT)
    try:
        return validate(json.loads(Path(path).read_text()))
    except (OSError, ValueError):
        return dict(DEFAULT)


def save(path: Path, prefs: dict) -> dict:
    clean = validate(prefs)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=1))
    os.replace(tmp, path)
    return clean
