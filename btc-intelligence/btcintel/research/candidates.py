"""Cuatro candidatos causales con la misma interfaz: señal(t) -> {dir, entry, stop, tp} | None.

t = cierre de una vela de 1h (ms). Solo se usan velas con cierre <= t. Cada candidato memoriza su resultado por t.
El stop mínimo/máximo (0.3 %-3 %) lo impone el arnés; aquí se acota para no descartar por ruido.
"""
from __future__ import annotations

import numpy as np

from .. import indicators as ind
from .. import orderflow as of
from ..bias import score_series
from ..setup import build_setup
from .harness import SP_MAX, SP_MIN, Market


def _pack(d: int, entry: float, stop: float, tp: float) -> dict | None:
    sp = abs(entry - stop) / entry
    if sp < SP_MIN:
        stop = entry * (1 - d * SP_MIN)
    elif sp > SP_MAX:
        return None
    return {"dir": d, "entry": float(entry), "stop": float(stop), "tp": float(tp)}


class Base:
    nombre = "base"

    def __init__(self, m: Market):
        self.m = m
        self._memo: dict[int, dict | None] = {}
        self.c, self.h, self.l = m.ah["c"], m.ah["h"], m.ah["l"]
        self.o, self.v, self.bv = m.ah["o"], m.ah["v"], m.ah["bv"]
        self.atr = ind.atr(self.h, self.l, self.c, 14)

    def señal(self, t: int) -> dict | None:
        if t not in self._memo:
            self._memo[t] = self._calc(t, self.m.n_closed_1h(t))
        return self._memo[t]

    def _calc(self, t: int, i: int) -> dict | None:   # i = nº de velas 1h cerradas; última = i-1
        raise NotImplementedError


class A_TendenciaRetroceso(Base):
    """Tendencia 4h (EMA20>EMA50 y cierre>EMA50) + retroceso a la zona EMA20(1h) con vela de rebote; stop bajo mínimo de 6h; tp 2R."""
    nombre = "A_tendencia4h_retroceso1h"

    def __init__(self, m: Market, rr: float = 2.0):
        super().__init__(m)
        c4 = m.a4["c"]
        self.e20_4, self.e50_4 = ind.ema(c4, 20), ind.ema(c4, 50)
        self.e20_1 = ind.ema(self.c, 20)
        self.rr = rr

    def _calc(self, t, i):
        j = self.m.n_closed_4h(t)
        if i < 60 or j < 55 or not self.atr[i - 1] == self.atr[i - 1]:
            return None
        c4 = self.m.a4["c"][j - 1]
        up, dn = self.e20_4[j - 1] > self.e50_4[j - 1] and c4 > self.e50_4[j - 1], \
            self.e20_4[j - 1] < self.e50_4[j - 1] and c4 < self.e50_4[j - 1]
        d = 1 if up else -1 if dn else 0
        if not d:
            return None
        k, a, e = i - 1, float(self.atr[i - 1]), float(self.e20_1[i - 1])
        px = float(self.c[k])
        in_zone = (-0.5 * a <= d * (px - e) <= 0.25 * a)
        bounce = d * (self.c[k] - self.o[k]) > 0
        if not (in_zone and bounce):
            return None
        stop = (float(self.l[k - 5:k + 1].min()) - 0.25 * a) if d > 0 else (float(self.h[k - 5:k + 1].max()) + 0.25 * a)
        return _pack(d, px, stop, px + d * self.rr * abs(px - stop))


class B_RupturaRango24h(Base):
    """Ruptura del rango previo de 24 h (Donchian) tras compresión (ancho del rango en el 50 % inferior de 30 días); stop a 1.5 ATR; tp 2R."""
    nombre = "B_ruptura24h_vol"

    def __init__(self, m: Market, rr: float = 2.0, pct_max: float = 0.5):
        super().__init__(m)
        n = len(self.c)
        w = np.full(n, np.nan)
        for k in range(24, n):
            w[k] = (self.h[k - 24:k].max() - self.l[k - 24:k].min()) / self.c[k - 1]   # rango de las 24 velas previas a k
        self.w, self.rr, self.pct_max = w, rr, pct_max

    def _calc(self, t, i):
        k = i - 1
        if k < 24 * 30 or not self.atr[k] == self.atr[k]:
            return None
        if not ind.pct_rank(self.w, k, 24 * 30) <= self.pct_max:
            return None
        hi, lo = float(self.h[k - 24:k].max()), float(self.l[k - 24:k].min())
        px, a = float(self.c[k]), float(self.atr[k])
        d = 1 if px > hi else -1 if px < lo else 0
        if not d:
            return None
        stop = px - d * 1.5 * a
        return _pack(d, px, stop, px + d * self.rr * abs(px - stop))


def value_area(h: np.ndarray, l: np.ndarray, v: np.ndarray, nb: int = 60, share: float = 0.7) -> tuple[float, float, float]:
    """(VAL, VAH, POC) aproximado: el volumen de cada vela se reparte uniforme sobre su rango."""
    lo, hi = float(l.min()), float(h.max())
    if hi <= lo:
        return lo, hi, lo
    edges = np.linspace(lo, hi, nb + 1)
    prof = np.zeros(nb)
    for hh, ll, vv in zip(h, l, v):
        ov = np.clip(np.minimum(edges[1:], hh) - np.maximum(edges[:-1], ll), 0, None)
        s = ov.sum()
        prof += vv * ov / s if s > 0 else 0
    p = int(prof.argmax())
    a = b = p
    acc = prof[p]
    while acc < share * prof.sum() and (a > 0 or b < nb - 1):
        up = prof[b + 1] if b < nb - 1 else -1
        dn = prof[a - 1] if a > 0 else -1
        if up >= dn:
            b += 1
            acc += prof[b]
        else:
            a -= 1
            acc += prof[a]
    return float(edges[a]), float(edges[b + 1]), float((edges[p] + edges[p + 1]) / 2)


class C_ReversionVA(Base):
    """Reversión en VAH/VAL del perfil de 48 h cuando el CVD de las últimas 2 velas va en contra del extremo y no hay tendencia
    fuerte (|cierre-EMA50 4h| < 3 ATR·2); stop tras el extremo de 3 velas; tp en el POC (exige >= 1.2R)."""
    nombre = "C_reversion_VAH_VAL_cvd"

    def __init__(self, m: Market):
        super().__init__(m)
        self.e50_4 = ind.ema(m.a4["c"], 50)

    def _calc(self, t, i):
        k, j = i - 1, self.m.n_closed_4h(t)
        if k < 60 or j < 55 or not self.atr[k] == self.atr[k]:
            return None
        px, a = float(self.c[k]), float(self.atr[k])
        if abs(px - self.e50_4[j - 1]) > 6 * a:
            return None
        val, vah, poc = value_area(self.h[k - 47:k + 1], self.l[k - 47:k + 1], self.v[k - 47:k + 1])
        cvd2 = float(2 * self.bv[k - 1:k + 1].sum() - self.v[k - 1:k + 1].sum())
        if px >= vah - 0.1 * a and cvd2 < 0:
            d = -1
        elif px <= val + 0.1 * a and cvd2 > 0:
            d = 1
        else:
            return None
        stop = (float(self.l[k - 2:k + 1].min()) - 0.25 * a) if d > 0 else (float(self.h[k - 2:k + 1].max()) + 0.25 * a)
        if d * (poc - px) < 1.2 * abs(px - stop):
            return None
        return _pack(d, px, stop, poc)


class D_SetupActual(Base):
    """Setup actual de btcintel/setup.py con la dirección del puntaje de bias (|score| >= 0.30 = umbral 'enter').
    Solo escenarios 'principal' operables con entrada 'ahora' (los de 'retroceso' son límites; el arnés entra a mercado).
    No incluye la máquina de estados/histéresis del sesgo en vivo: es una aproximación causal."""
    nombre = "D_setup_actual"

    def __init__(self, m: Market, enter: float = 0.30, ventana: int = 500):
        super().__init__(m)
        self.sc = score_series(m.ah)["score"]
        self.enter, self.ventana = enter, ventana

    def _calc(self, t, i):
        k = i - 1
        s = float(self.sc[k])
        if k < 100 or abs(s) < self.enter:
            return None
        d = 1 if s > 0 else -1
        lo = max(0, i - self.ventana)
        ser = {"1h": {kk: self.m.ah[kk][lo:i] for kk in ("t", "o", "h", "l", "c", "v", "bv")}}
        try:
            r = build_setup({"dir": "LONG" if d > 0 else "SHORT", "dir_code": d}, ser, float(self.c[k]), t)
        except Exception:  # noqa: BLE001
            return None
        if not r.get("disponible"):
            return None
        e = next((x for x in r["escenarios"] if x["id"] == "principal" and x["operable"] and x["tipo"] == "ahora"), None)
        if not e:
            return None
        return {"dir": d, "entry": e["entry"], "stop": e["stop"], "tp": e["tp1"]}


class E_SetupFlujo(D_SetupActual):
    """D + confirmación de flujo de órdenes (orderflow.py) sobre velas 1h cerradas: solo opera si el score de flujo coincide con
    la dirección (>= `umbral`). APROXIMACIÓN: el histórico no trae aggTrades ni footprint, el delta sale de taker_buy_volume de
    klines (aprox=True, real=False, sin stacked imbalances/big trades/OI/liquidaciones). Hay que validarlo con el arnés real."""
    nombre = "E_setup_actual_flujo"

    def __init__(self, m: Market, umbral: float = 0.15, ventana: int = 500):
        super().__init__(m, ventana=ventana)
        self.umbral = umbral

    def _flujo(self, i: int) -> dict:
        lo = max(0, i - 240)
        a = {kk: self.m.ah[kk][lo:i] for kk in ("t", "o", "h", "l", "c", "v", "bv")}
        return of.compute_tf(a, tf_ms=3_600_000, aprox=True)

    def _calc(self, t, i):
        r = super()._calc(t, i)
        if r is None:
            return None
        return self._filtra(r, self._flujo(i), i)

    def _filtra(self, r: dict, fl: dict, i: int) -> dict | None:
        return r if r["dir"] * fl["score"] >= self.umbral else None


class F_SetupAbsorcion(E_SetupFlujo):
    """D + absorción activa a favor en la zona de entrada: alguna de las últimas `vela_atras` velas 1h cerradas tuvo absorción del
    lado de la entrada y su precio está a <= 1 ATR 1h de la entrada. Misma aproximación (taker_buy de klines) que E.
    Nota empírica (2026-01..03): la absorción 1h sola dispara ~5 % de las velas y casi nunca coincide con la dirección de D."""
    nombre = "F_setup_actual_absorcion"

    def __init__(self, m: Market, vela_atras: int = 12, **kw):
        super().__init__(m, **kw)
        self.vela_atras = vela_atras
        self._ab: dict[int, dict | None] = {}

    def _absorcion(self, j: int) -> dict | None:
        if j not in self._ab:
            lo = max(0, j - 240)
            a = {kk: self.m.ah[kk][lo:j] for kk in ("t", "o", "h", "l", "c", "v", "bv")}
            self._ab[j] = of.absorcion(a, None, real=False)
        return self._ab[j]

    def _filtra(self, r, fl, i):
        a = float(self.atr[i - 1])
        if not a == a:
            return None
        for j in range(i, i - self.vela_atras, -1):
            ab = self._absorcion(j)
            if ab and ab["lado"] == r["dir"] and ab.get("precio") and abs(ab["precio"] - r["entry"]) <= a:
                return r
        return None


def all_candidates(m: Market) -> list[Base]:
    return [A_TendenciaRetroceso(m), B_RupturaRango24h(m), C_ReversionVA(m), D_SetupActual(m), E_SetupFlujo(m), F_SetupAbsorcion(m)]
