"""Contexto adicional de mercado (posicionamiento, presión taker, basis, flujo spot vs perpetuo, prima Coinbase, DVOL).

Reglas:
- Todo es CAUSAL: cada función recibe series [(t, v)] y un instante T y solo mira t <= T.
- Las MISMAS funciones las usan el motor en vivo (Engine.tick) y `learn --from-db`, así lo aprendido coincide con lo vivo.
- Las direcciones son HIPÓTESIS de lectura (contrarian / seguimiento), no hechos: `learn` estima el signo real con datos
  grabados. Los pesos en el score en vivo son 0 (signals.MICRO_W) hasta que el modelo aprendido las valide.
- Todas las evidencias son kind="contexto" (columna `clave|contexto` en learn).
"""
from __future__ import annotations

import bisect
import math

import numpy as np

from .features import Evidence, _clip01

# evidencia -> clave de peso en MICRO_W
KEY_W = {"ls_global_extremo": "ls", "ls_top_extremo": "ls", "taker_presion": "taker", "basis_extremo": "basis",
         "divergencia_spot_perp": "spot", "prima_coinbase": "prem"}
EXTRA_COLUMNS = [f"{k}|contexto" for k in KEY_W]
# claves de la tabla ctx
K_LS_GLOBAL, K_LS_TOP, K_TAKER, K_BASIS, K_DVOL, K_PREM = "ls_global", "ls_top", "taker_ratio", "basis_rate", "dvol", "cb_prem_bps"
K_FLOW = ("flow_perp_net_usd", "flow_perp_tot_usd", "flow_spot_net_usd", "flow_spot_tot_usd")   # por minuto cerrado
CTX_KEYS = (K_LS_GLOBAL, K_LS_TOP, K_TAKER, K_BASIS, K_DVOL, K_PREM) + K_FLOW
POLL_MS = 300_000      # periodo de los datos de futuros (5 m)
PREM_EVERY_MS = 10_000


def _slice(series: list[tuple[int, float]], lo: int, T: int) -> list[float]:
    """Valores con lo < t <= T (series ordenada por t)."""
    a = bisect.bisect_right(series, lo, key=lambda x: x[0])
    b = bisect.bisect_right(series, T, key=lambda x: x[0])
    return [v for _, v in series[a:b]]


def _z_last(vals: list[float], min_n: int) -> float | None:
    """z-score del último valor frente a los anteriores de la ventana (el último no entra en la media/desviación)."""
    if len(vals) < min_n + 1:
        return None
    prev = np.asarray(vals[:-1], dtype=float)
    sd = float(prev.std())
    if sd < 1e-12:
        return None
    return (vals[-1] - float(prev.mean())) / sd


def positioning_evidence(series: list[tuple[int, float]], T: int, key: str, contrarian: bool) -> list[Evidence]:
    """Ratio largos/cortos (cuentas globales o posiciones de top traders): extremo vs las últimas 24 h (z de log-ratio)."""
    vals = [math.log(v) for v in _slice(series, T - 86_400_000, T) if v > 0]
    z = _z_last(vals, 48)
    if z is None or abs(z) < 1.5:
        return []
    d = (-1 if z > 0 else 1) if contrarian else (1 if z > 0 else -1)
    who = "cuentas minoristas" if key == "ls_global_extremo" else "top traders (posición)"
    return [Evidence(key, d, _clip01((abs(z) - 1.5) / 2.0), "contexto",
                     f"Posicionamiento de {who} {'muy largo' if z > 0 else 'muy corto'} (z={z:+.1f} vs 24 h); lectura "
                     f"{'contraria' if contrarian else 'de seguimiento'} (hipótesis sin validar).", 1.0)]


def taker_evidence(series: list[tuple[int, float]], T: int) -> list[Evidence]:
    """Presión taker de futuros: media del log(compra/venta) de las últimas 3 muestras de 5 m (>= 3 en 20 min)."""
    vals = [math.log(v) for v in _slice(series, T - 1_200_000, T) if v > 0][-3:]
    if len(vals) < 3:
        return []
    m = sum(vals) / 3
    if abs(m) < 0.05:
        return []
    d = 1 if m > 0 else -1
    return [Evidence("taker_presion", d, _clip01((abs(m) - 0.05) / 0.25), "contexto",
                     f"Los takers de futuros {'compran' if d > 0 else 'venden'} más (compra/venta {math.exp(m):.2f} en 15 min).", 1.0)]


def basis_evidence(series: list[tuple[int, float]], T: int) -> list[Evidence]:
    """Basis del perpetuo (basisRate) extremo vs 24 h; contrarian (hipótesis: apalancamiento alcista saturado)."""
    z = _z_last(_slice(series, T - 86_400_000, T), 48)
    if z is None or abs(z) < 1.5:
        return []
    d = -1 if z > 0 else 1
    return [Evidence("basis_extremo", d, _clip01((abs(z) - 1.5) / 2.0), "contexto",
                     f"Basis del perpetuo {'inusualmente alto' if z > 0 else 'inusualmente bajo'} (z={z:+.1f} vs 24 h); "
                     "lectura contraria (hipótesis sin validar).", 1.0)]


def spot_perp_evidence(flow: list[tuple[int, float, float, float, float]], T: int, win_ms: int) -> list[Evidence]:
    """Divergencia CVD spot vs perpetuo en la ventana. flow = [(t_cierre_minuto, perp_net, perp_tot, spot_net, spot_tot)] USD.
    Hipótesis: movimiento liderado por el perpetuo sin acompañamiento spot es más frágil (dirección opuesta al flujo perp)."""
    rows = [r for r in flow if T - win_ms < r[0] <= T]
    pt = sum(r[2] for r in rows)
    st = sum(r[4] for r in rows)
    if len(rows) < max(3, win_ms // 60_000 // 2) or pt <= 0 or st <= 0:
        return []
    pr = sum(r[1] for r in rows) / pt
    sr = sum(r[3] for r in rows) / st
    diff = pr - sr
    if abs(pr) < 0.1 or abs(diff) < 0.15 or pr * diff <= 0:   # flujo perp relevante y MÁS extremo que el spot
        return []
    d = -1 if pr > 0 else 1
    return [Evidence("divergencia_spot_perp", d, _clip01((abs(diff) - 0.15) / 0.4), "contexto",
                     f"Flujo {'comprador' if pr > 0 else 'vendedor'} en perpetuo ({pr * 100:+.0f}%) sin acompañamiento spot "
                     f"({sr * 100:+.0f}%): movimiento más frágil (hipótesis sin validar).", 1.0)]


def premium_evidence(prem: list[tuple[int, float]], T: int) -> list[Evidence]:
    """Prima Coinbase (bps): media de los últimos 30 s vs distribución de la última hora (z). Seguimiento (hipótesis)."""
    recent = _slice(prem, T - 30_000, T)
    base = _slice(prem, T - 3_600_000, T - 30_000)
    if not recent or len(base) < 60:
        return []
    sd = float(np.std(base))
    if sd < 1e-9:
        return []
    cur = sum(recent) / len(recent)
    z = (cur - float(np.mean(base))) / sd
    if abs(z) < 2.0 or abs(cur) < 1.0:
        return []
    d = 1 if cur > 0 else -1
    return [Evidence("prima_coinbase", d, _clip01((abs(z) - 2.0) / 3.0), "contexto",
                     f"Coinbase cotiza {'sobre' if d > 0 else 'bajo'} Binance ({cur:+.1f} pb, z={z:+.1f} vs 1 h); "
                     "lectura de seguimiento (hipótesis sin validar).", 1.0)]


def dvol_context(dvol: list[tuple[int, float]], T: int) -> dict | None:
    """Régimen de volatilidad implícita (DVOL): nivel y percentil de las últimas 48 h. Contexto puro, sin dirección."""
    vals = _slice(dvol, T - 172_800_000, T)
    if len(vals) < 100:
        return None
    cur = vals[-1]
    rank = sum(1 for v in vals if v <= cur) / len(vals)
    return {"dvol": round(cur, 2), "pctil_48h": round(rank, 3),
            "regimen": "alta" if rank > 0.8 else "baja" if rank < 0.2 else "normal"}


def candidate_evidence(s: dict[str, list[tuple[int, float]]], flow: list, T: int, win_ms: int) -> list[Evidence]:
    """Todas las evidencias candidatas con peso 1.0 (para la tarjeta del panel y para columnas de `learn`)."""
    return (positioning_evidence(s.get(K_LS_GLOBAL, []), T, "ls_global_extremo", True)
            + positioning_evidence(s.get(K_LS_TOP, []), T, "ls_top_extremo", False)
            + taker_evidence(s.get(K_TAKER, []), T)
            + basis_evidence(s.get(K_BASIS, []), T)
            + spot_perp_evidence(flow, T, win_ms)
            + premium_evidence(s.get(K_PREM, []), T))


def with_live_weights(evs: list[Evidence], w: dict[str, float], drop_zero: bool) -> list[Evidence]:
    """Asigna el peso VIVO (MICRO_W) a cada evidencia. drop_zero=True (score en vivo): con peso 0 no entra.
    drop_zero=False (learn): se conserva con peso 0 para que cuente en las columnas pero no en la línea base de reglas."""
    from dataclasses import replace
    out = [replace(e, weight=w.get(KEY_W[e.key], 0.0)) for e in evs]
    return [e for e in out if e.weight > 0] if drop_zero else out


class ExtraState:
    """Estado en memoria de las series de contexto (misma forma de datos que lee learn desde la tabla ctx)."""
    CAP = 20_000

    def __init__(self) -> None:
        self.s: dict[str, list[tuple[int, float]]] = {k: [] for k in (K_LS_GLOBAL, K_LS_TOP, K_TAKER, K_BASIS, K_DVOL, K_PREM)}
        self.flow: list[tuple[int, float, float, float, float]] = []
        self._acc: dict[int, list[float]] = {}      # minuto -> [perp_net, perp_tot, spot_net, spot_tot]
        self._closed = 0                            # último minuto cerrado (índice)
        self.cb: tuple[int, float] | None = None    # (t, precio) del último ticker de Coinbase
        self.spot_last: tuple[int, float] | None = None
        self._last_prem = 0

    # --- series simples ---
    def add(self, key: str, t: int, v: float) -> bool:
        """Añade (t, v) si es posterior al último dato de la serie (sin duplicados ni retrocesos). True si entró."""
        ser = self.s[key]
        if ser and t <= ser[-1][0]:
            return False
        ser.append((int(t), float(v)))
        if len(ser) > self.CAP:
            del ser[: self.CAP // 4]
        return True

    # --- flujo por minuto ---
    def _bucket(self, ts: int) -> list[float] | None:
        m = ts // 60_000
        if m <= self._closed:
            return None            # minuto ya cerrado: el dato tardío se descarta (igual que en lo grabado)
        return self._acc.setdefault(m, [0.0, 0.0, 0.0, 0.0])

    def on_perp(self, ts: int, usd: float, sell: bool) -> None:
        b = self._bucket(ts)
        if b is not None:
            b[0] += -usd if sell else usd
            b[1] += usd

    def on_spot(self, ts: int, price: float, usd: float, sell: bool) -> None:
        self.spot_last = (ts, price)
        b = self._bucket(ts)
        if b is not None:
            b[2] += -usd if sell else usd
            b[3] += usd

    def close_minutes(self, now: int, grace_ms: int = 2_000) -> list[tuple[int, float, float, float, float]]:
        """Cierra los minutos completos (con `grace_ms` de holgura). Devuelve las filas nuevas (t_cierre, pn, pt, sn, st)."""
        out = []
        for m in sorted(k for k in self._acc if (k + 1) * 60_000 + grace_ms <= now):
            pn, pt, sn, st = self._acc.pop(m)
            self._closed = max(self._closed, m)
            row = ((m + 1) * 60_000, pn, pt, sn, st)
            self.flow.append(row)
            out.append(row)
        if len(self.flow) > 3000:
            del self.flow[:1000]
        return out

    # --- Coinbase ---
    def on_cb(self, ts: int, price: float) -> None:
        self.cb = (ts, price)

    def sample_premium(self, now: int, ref_price: float) -> tuple[int, float] | None:
        """Prima (bps) de Coinbase vs el precio de referencia de Binance (spot si es reciente, si no perpetuo).
        Incluye la desviación USDT/USD (no se separa: es parte de la señal). Muestra cada 10 s con datos < 5 s."""
        if self.cb is None or now - self._last_prem < PREM_EVERY_MS or now - self.cb[0] > 5_000:
            return None
        ref = self.spot_last[1] if self.spot_last and now - self.spot_last[0] < 5_000 else ref_price
        if not ref or ref != ref:
            return None
        self._last_prem = now
        bps = (self.cb[1] / ref - 1) * 1e4
        return (now, bps) if self.add(K_PREM, now, bps) else None

    # --- vistas ---
    def candidates(self, T: int, win_ms: int) -> list[Evidence]:
        return candidate_evidence(self.s, self.flow, T, win_ms)

    def live_evidence(self, T: int, win_ms: int, w: dict[str, float]) -> list[Evidence]:
        """Evidencias para el score en vivo: solo las de peso > 0 (con los pesos actuales: ninguna)."""
        if not any(w.get(k, 0.0) > 0 for k in KEY_W.values()):
            return []
        return with_live_weights(self.candidates(T, win_ms), w, True)

    def view(self, T: int, win_ms: int = 600_000) -> dict:
        last = {k: (v[-1][1] if v else None) for k, v in self.s.items()}
        age = {k: (T - v[-1][0] if v else None) for k, v in self.s.items()}
        rows = [r for r in self.flow if T - win_ms < r[0] <= T]
        pt, st = sum(r[2] for r in rows), sum(r[4] for r in rows)
        return {"last": last, "age_ms": age,
                "cvd_10m": {"perp_ratio": round(sum(r[1] for r in rows) / pt, 3) if pt else None,
                            "spot_ratio": round(sum(r[3] for r in rows) / st, 3) if st else None,
                            "perp_usd": round(sum(r[1] for r in rows)), "spot_usd": round(sum(r[3] for r in rows))},
                "dvol": dvol_context(self.s[K_DVOL], T),
                "candidatas": [e.as_dict() for e in self.candidates(T, win_ms)]}
