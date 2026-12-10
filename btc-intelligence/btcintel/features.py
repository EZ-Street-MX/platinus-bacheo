"""Cálculo de características sobre velas + detectores basados en velas.

Los MISMOS detectores se usan en vivo y en backtest: `compute(arrays)` produce series causales y
`bar_evidence(f, i)` solo lee índices <= i. Una prueba verifica que no hay información futura.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import indicators as ind


@dataclass(slots=True)
class Evidence:
    key: str          # identificador estable (para dedupe/estadística)
    direction: int    # +1 alcista, −1 bajista, 0 neutral/contexto
    strength: float   # 0..1
    kind: str         # "anticipa" (antes del movimiento) | "confirma" (movimiento ya en curso) | "contexto"
    text: str         # explicación sencilla en español
    weight: float = 1.0

    def as_dict(self) -> dict:
        return {"key": self.key, "dir": self.direction, "strength": round(self.strength, 3),
                "kind": self.kind, "text": self.text, "weight": self.weight}


@dataclass
class Features:
    a: dict[str, np.ndarray]
    atr: np.ndarray
    rsi: np.ndarray
    ema_f: np.ndarray
    ema_s: np.ndarray
    macd_h: np.ndarray
    vwap: np.ndarray
    st_dir: np.ndarray
    st_line: np.ndarray
    bbw: np.ndarray
    delta: np.ndarray
    cvd: np.ndarray
    ret_sd: np.ndarray        # desviación estándar móvil de log-retornos (ventana 100, causal)
    extra: dict = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.a["c"])


def compute(a: dict[str, np.ndarray]) -> Features:
    h, l, c, v, bv, t = a["h"], a["l"], a["c"], a["v"], a["bv"], a["t"]
    delta = 2 * bv - v
    _, _, mh = ind.macd(c)
    st_line, st_dir = ind.supertrend(h, l, c)
    lr = np.diff(np.log(c), prepend=np.log(c[0])) if len(c) else c
    sd = np.full(len(c), np.nan)
    n = 100
    if len(c) >= 20:
        cs = np.cumsum(np.concatenate(([0.0], lr)))
        cs2 = np.cumsum(np.concatenate(([0.0], lr * lr)))
        for i in range(19, len(c)):
            j = max(1, i - n + 1)          # excluye lr[0] (siempre 0)
            m = i - j + 1
            mu = (cs[i + 1] - cs[j]) / m
            sd[i] = np.sqrt(max((cs2[i + 1] - cs2[j]) / m - mu * mu, 0.0))
    return Features(a=a, atr=ind.atr(h, l, c, 14), rsi=ind.rsi(c, 14), ema_f=ind.ema(c, 9), ema_s=ind.ema(c, 21),
                    macd_h=mh, vwap=ind.vwap(t, h, l, c, v), st_dir=st_dir, st_line=st_line,
                    bbw=ind.bb_width(c, 20), delta=delta, cvd=np.cumsum(delta), ret_sd=sd)


def _clip01(x: float) -> float:
    return float(min(1.0, max(0.0, x)))


def _robust_z(x: np.ndarray, i: int, n: int) -> float:
    """z robusto de x[i] frente a los n valores ANTERIORES (mediana/MAD)."""
    w = x[max(0, i - n): i]
    if len(w) < 10:
        return 0.0
    med = float(np.median(w))
    mad = float(np.median(np.abs(w - med))) * 1.4826
    if mad <= 1e-12:
        mad = float(np.std(w)) or 1e-12
    return (float(x[i]) - med) / mad


def bar_evidence(f: Features, i: int, flow_n: int = 10, swing_n: int = 20) -> list[Evidence]:
    """Detectores basados únicamente en velas hasta el índice i (inclusive)."""
    a = f.a
    c, h, l, v = a["c"], a["h"], a["l"], a["v"]
    out: list[Evidence] = []
    if i < 30 or np.isnan(f.atr[i]) or f.atr[i] <= 0:
        return out
    A = float(f.atr[i])
    s = slice(i - flow_n + 1, i + 1)

    # 1) Flujo agresivo neto (CVD de la ventana / volumen)
    vol = float(v[s].sum())
    if vol > 0:
        r = float(f.delta[s].sum()) / vol
        if abs(r) > 0.04:
            mv = (c[i] - c[i - flow_n]) / A
            d = 1 if r > 0 else -1
            kind = "confirma" if mv * d > 0.5 else "anticipa"
            out.append(Evidence("flujo_agresivo", d, _clip01(abs(r) / 0.3), kind,
                                f"{'Compras' if d > 0 else 'Ventas'} agresivas dominan: {abs(r) * 100:.0f}% neto del volumen "
                                f"en las últimas {flow_n} velas.", 1.5))

    # 2) Volumen anormal (z robusto contra las 50 velas previas)
    z = _robust_z(v, i, 50)
    if z > 3:
        d = 1 if f.delta[i] > 0 else -1 if f.delta[i] < 0 else 0
        out.append(Evidence("volumen_anormal", d, _clip01((z - 3) / 6), "confirma",
                            f"Volumen anormal ({z:.1f}σ robustas) con predominio {'comprador' if d > 0 else 'vendedor'}.", 1.0))

    # 3) Absorción: mucho flujo agresivo en un sentido y el precio no avanza => gana el lado pasivo
    k = 3
    sk = slice(i - k + 1, i + 1)
    dk = float(f.delta[sk].sum())
    zd = abs(dk) / (float(np.median(v[max(0, i - 50):i])) * k + 1e-12)
    prog = (c[i] - c[i - k]) / A * (1 if dk > 0 else -1)
    if zd > 0.6 and prog < 0.15:
        d = -1 if dk > 0 else 1
        out.append(Evidence("absorcion", d, _clip01(zd / 1.5) * _clip01(0.15 - prog + 0.3), "anticipa",
                            f"Absorción: {'compras' if dk > 0 else 'ventas'} agresivas fuertes sin avance del precio "
                            f"(posibles órdenes pasivas {'vendedoras' if dk > 0 else 'compradoras'} grandes).", 1.2))

    # 4) Divergencia precio–CVD en extremos (agotamiento)
    w = slice(i - swing_n, i)
    if c[i] >= np.max(h[w]) - 0.1 * A:
        j = i - swing_n + int(np.argmax(h[w]))
        if f.cvd[i] < f.cvd[j] - 0.05 * float(v[w].sum()):
            out.append(Evidence("divergencia_cvd", -1, 0.7, "anticipa",
                                "Divergencia bajista: el precio hace máximo nuevo pero el CVD (presión compradora) no lo confirma.", 1.3))
    if c[i] <= np.min(l[w]) + 0.1 * A:
        j = i - swing_n + int(np.argmin(l[w]))
        if f.cvd[i] > f.cvd[j] + 0.05 * float(v[w].sum()):
            out.append(Evidence("divergencia_cvd", 1, 0.7, "anticipa",
                                "Divergencia alcista: el precio hace mínimo nuevo pero la presión vendedora (CVD) no lo confirma.", 1.3))

    # 5) Compresión de volatilidad (dirección desconocida: contexto)
    pr = ind.pct_rank(f.bbw, i, 300)
    if pr == pr and pr < 0.1:
        out.append(Evidence("compresion_volatilidad", 0, _clip01((0.1 - pr) / 0.1), "contexto",
                            f"Volatilidad comprimida (ancho de bandas en percentil {pr * 100:.0f} de las últimas 300 velas): "
                            "suele preceder un movimiento fuerte, sin indicar dirección.", 0.0))

    # 6) Ruptura de soporte/resistencia y trampas
    prev_hi = float(np.max(h[i - swing_n:i - 1]))
    prev_lo = float(np.min(l[i - swing_n:i - 1]))
    zv = _robust_z(v, i, 50)
    if c[i] > prev_hi and zv > 1:
        out.append(Evidence("ruptura", 1, _clip01(zv / 5), "confirma",
                            f"Ruptura de resistencia {prev_hi:,.0f} con volumen elevado.", 1.2))
    elif c[i] < prev_lo and zv > 1:
        out.append(Evidence("ruptura", -1, _clip01(zv / 5), "confirma",
                            f"Ruptura de soporte {prev_lo:,.0f} con volumen elevado.", 1.2))
    if h[i - 1] > prev_hi and c[i] < prev_hi and f.delta[i] < 0:
        out.append(Evidence("trampa", -1, 0.6, "anticipa",
                            f"Posible trampa alcista: superó {prev_hi:,.0f} y regresó al rango con ventas agresivas.", 1.2))
    if l[i - 1] < prev_lo and c[i] > prev_lo and f.delta[i] > 0:
        out.append(Evidence("trampa", 1, 0.6, "anticipa",
                            f"Posible trampa bajista: perdió {prev_lo:,.0f} y recuperó el rango con compras agresivas.", 1.2))

    # 7) Tendencia (indicadores rezagados: confirman, no anticipan)
    tr = 0
    tr += 1 if f.ema_f[i] > f.ema_s[i] else -1
    tr += int(f.st_dir[i])
    tr += 1 if f.macd_h[i] > 0 else -1
    tr += 1 if c[i] > f.vwap[i] else -1
    if abs(tr) >= 3:
        d = 1 if tr > 0 else -1
        out.append(Evidence("tendencia", d, abs(tr) / 4, "confirma",
                            f"Tendencia {'alcista' if d > 0 else 'bajista'} en EMA 9/21, Supertrend, MACD y VWAP "
                            f"({abs(tr)}/4 coinciden). Indicadores rezagados.", 0.8))

    # 8) RSI extremo: contexto contrario (sobrecompra/sobreventa)
    r = f.rsi[i]
    if r == r and (r > 75 or r < 25):
        d = -1 if r > 75 else 1
        out.append(Evidence("rsi_extremo", d, _clip01((abs(r - 50) - 25) / 15), "contexto",
                            f"RSI {r:.0f}: {'sobrecompra' if r > 75 else 'sobreventa'}; riesgo de rebote en contra.", 0.5))
    return out


def swing_levels(f: Features, i: int, k: int = 3, lookback: int = 200) -> tuple[list[float], list[float]]:
    """Pivotes confirmados (fractales de k velas) antes de i: (soportes, resistencias)."""
    h, l = f.a["h"], f.a["l"]
    sup, res = [], []
    for j in range(max(k, i - lookback), i - k + 1):
        if h[j] == np.max(h[j - k:j + k + 1]):
            res.append(float(h[j]))
        if l[j] == np.min(l[j - k:j + k + 1]):
            sup.append(float(l[j]))
    return sup, res
