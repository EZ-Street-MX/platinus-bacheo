"""Sesgo direccional persistente (LONG / SHORT / SIN VENTAJA) para movimientos de 1-5 % en horas-días.

Responde "¿ahora mismo conviene más un long o un short?" sin alternar long-short-long. Todo es CAUSAL: con velas
cerradas a `now_ms` y sin datos futuros. Sin LLM. Sin parámetros ajustados con datos: pesos y umbrales fijados a priori
(ver DECISIONS.md, sección "Sesgo direccional"); su valor real lo decide `backtest/bias_bt.py` con datos reales.

Puntaje en [-1, 1] = regimen x suma ponderada de 4 componentes (cada uno en [-1, 1]), calculados sobre velas de 1h
(4h y 1d se derivan de 1h alineadas a UTC y solo con grupos YA cerrados):
  - momentum (0.40): retorno de 24h/72h/168h dividido entre la volatilidad esperada (sigma_1h * sqrt(k)), tanh.
    Momentum de series temporales: Moskowitz, Ooi y Pedersen (2012), "Time series momentum", Journal of Financial
    Economics 104(2):228-250 (retorno pasado escalado por volatilidad predice el signo del retorno futuro; en
    cripto lo documentan Liu y Tsyvinski (2021), "Risks and Returns of Cryptocurrency", RFS 34(6)).
  - tendencia (0.30): precio vs EMA50 de 4h (en ATR), EMA20 vs EMA50 de 1h (en ATR), Supertrend 1h y 4h.
  - estructura (0.20): tendencia HH/HL-LH/LL (structure.scan) en 1h, 4h y 1d.
  - flujo (0.10): CVD de las últimas 4h / volumen de 4h (volumen comprador agresivo de las klines).
  - regimen (regime.classify_series sobre 1h): en lateral o indefinido el puntaje se multiplica por 0.75.
Niveles (levels.key_levels) y posicionamiento extremo (funding/long-short/basis) NO entran al puntaje: no hay 12 meses de
historia gratuita para validarlos (long-short y basis: 30 días) => salen como "avisos" (peso 0, como en el resto del repo).

Estabilidad (máquina de estados `_transition`, compartida por el motor en vivo y por el backtest):
  - evaluación como mucho una vez por cierre de vela de 15 m;
  - entrar con |puntaje| >= 0.30; salir a SIN VENTAJA si cae bajo 0.10 a favor; invertir solo cruzando 0.30 contrario;
  - permanencia mínima de 4 h en cualquier estado (salvo el estado inicial) excepto invalidación: cierre de 15 m al
    otro lado del nivel de invalidación (último swing de 4h confirmado, acotado a [1, 3] ATR de 4h; se arrastra a favor
    con cada swing nuevo de 4h y con una salida "chandelier": mejor cierre desde la entrada -/+ 3 ATR de 4h).
La "fuerza" (|puntaje|) NO es una probabilidad. El acierto histórico sale de `evaluate_changes` / `bias_stats`.
"""
from __future__ import annotations

import math

import numpy as np

from . import indicators as ind
from .regime import classify_series, regime_name
from .structure import scan

H_MS = 3_600_000
M15_MS = 900_000
DAY_MS = 86_400_000
WEEK_MS = 7 * DAY_MS

DIR_NAME = {1: "LONG", -1: "SHORT", 0: "SIN VENTAJA"}
WEIGHTS = {"momentum": 0.40, "tendencia": 0.30, "estructura": 0.20, "flujo": 0.10}
PARAMS = {
    "enter": 0.30, "exit": 0.10, "min_dwell_ms": 4 * H_MS, "step_ms": M15_MS,
    "lateral_mult": 0.75, "mom_h": (24, 72, 168), "vol_span": 168, "flow_scale": 0.05,
    "inv_min_atr": 1.0, "inv_max_atr": 3.0, "inv_default_atr": 1.5,
    "max_1h": 1200,            # ventana de 1h usada en vivo (50 días): suficiente para EMA/regimen/estructura 1d
}
HORIZONS_MS = {"4h": 4 * H_MS, "24h": 24 * H_MS, "72h": 72 * H_MS}


# ----------------------------------------------------------------------------- utilidades causales
def _arr(a: dict, k: str) -> np.ndarray:
    return np.asarray(a[k], dtype=float)


def _closed(a: dict, tf_ms: int, now_ms: int) -> dict[str, np.ndarray]:
    """Solo velas cerradas a now_ms (t + tf <= now)."""
    t = _arr(a, "t")
    m = t + tf_ms <= now_ms
    return {k: np.asarray(v, dtype=float)[m] for k, v in a.items() if k in ("t", "o", "h", "l", "c", "v", "bv")}


def htf_aligned(a1h: dict, k: int) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Agrega 1h en grupos UTC de k horas. Devuelve (velas agregadas, pos) con pos[i] = índice del último grupo
    COMPLETO y cerrado al cierre de la vela 1h i (-1 si ninguno). Un grupo incompleto (faltan horas) se descarta."""
    t = _arr(a1h, "t").astype(np.int64)
    if len(t) == 0:
        return {x: np.array([]) for x in ("t", "o", "h", "l", "c", "v", "bv")}, np.array([], dtype=int)
    gid = t // (k * H_MS)
    ug, first, cnt = np.unique(gid, return_index=True, return_counts=True)
    last = first + cnt - 1
    o, h, l, c = _arr(a1h, "o"), _arr(a1h, "h"), _arr(a1h, "l"), _arr(a1h, "c")
    v = _arr(a1h, "v") if "v" in a1h else np.zeros(len(t))
    bv = _arr(a1h, "bv") if "bv" in a1h else np.zeros(len(t))
    g = {"t": (ug * k * H_MS).astype(float), "o": o[first], "c": c[last],
         "h": np.maximum.reduceat(h, first), "l": np.minimum.reduceat(l, first),
         "v": np.add.reduceat(v, first), "bv": np.add.reduceat(bv, first)}
    full = cnt == k
    keep = np.nonzero(full)[0]
    g = {x: y[keep] for x, y in g.items()}
    # índice 1h que cierra cada grupo completo
    close_idx = last[keep]
    pos = np.searchsorted(close_idx, np.arange(len(t)), side="right") - 1
    return g, pos


def _take(x: np.ndarray, pos: np.ndarray, fill=np.nan) -> np.ndarray:
    out = np.full(len(pos), fill, dtype=float)
    ok = pos >= 0
    if len(x):
        out[ok] = x[pos[ok]]
    return out


def _last_swing(a: dict, kind: str) -> np.ndarray:
    """Precio del último swing (H/L) CONFIRMADO conocido al cierre de cada vela (NaN antes del primero)."""
    s = scan(a)
    out = np.full(len(a["c"]), np.nan)
    for w in s["swings"]:
        if w["tipo"] == kind:
            out[w["conf"]:] = w["precio"]
    return out, s["trend"].astype(float)


# ----------------------------------------------------------------------------- puntaje por vela 1h
def score_series(a1h: dict, params: dict | None = None) -> dict[str, np.ndarray]:
    """Componentes y puntaje por vela de 1h (valor en i conocido al cierre de i). Prefijos del arreglo dan el mismo
    resultado (causal). Claves: score, momentum, tendencia, estructura, flujo, mult, regime, atr4, swing_lo4,
    swing_hi4, r24, r72, r168, z168, flow_imb, st1, st4, tr1, tr4, tr1d, c."""
    p = {**PARAMS, **(params or {})}
    c = _arr(a1h, "c")
    h, l = _arr(a1h, "h"), _arr(a1h, "l")
    N = len(c)
    nan = np.full(N, np.nan)
    if N < 30:
        z = np.zeros(N)
        return {"score": z, "momentum": z, "tendencia": z, "estructura": z, "flujo": z, "mult": z + 1,
                "regime": np.full(N, -1), "atr4": nan, "swing_lo4": nan, "swing_hi4": nan, "r24": nan, "r72": nan,
                "r168": nan, "z168": nan, "flow_imb": nan, "st1": z, "st4": z, "tr1": z, "tr4": z, "tr1d": z, "c": c}
    lc = np.log(c)
    lr = np.diff(lc, prepend=lc[0])
    # volatilidad 1h EWMA (incluye la vela actual)
    var = ind.ema(lr * lr, p["vol_span"])
    var[: min(N, 24)] = np.nan
    sig = np.sqrt(var)
    moms, rk = [], {}
    for k in p["mom_h"]:
        r = np.full(N, np.nan)
        r[k:] = lc[k:] - lc[:-k]
        rk[k] = r
        zk = r / (sig * math.sqrt(k))
        moms.append(np.tanh(np.nan_to_num(zk)))
    momentum = np.mean(moms, axis=0)
    z168 = rk[168] / (sig * math.sqrt(168)) if 168 in rk else nan
    # tendencia
    a4, pos4 = htf_aligned(a1h, 4)
    ad, posd = htf_aligned(a1h, 24)
    atr1 = ind.atr(h, l, c, 14)
    e20, e50 = ind.ema(c, 20), ind.ema(c, 50)
    t_1h = np.tanh(np.nan_to_num((e20 - e50) / atr1))
    t_1h[:50] = 0.0
    _, st1 = ind.supertrend(h, l, c)
    if len(a4["c"]) >= 15:
        atr4g = ind.atr(a4["h"], a4["l"], a4["c"], 14)
        e50_4 = ind.ema(a4["c"], 50)
        x4 = np.tanh(np.nan_to_num((a4["c"] - e50_4) / (2 * atr4g)))
        x4[:50] = 0.0
        _, st4g = ind.supertrend(a4["h"], a4["l"], a4["c"])
        lo4g, tr4g = _last_swing(a4, "L")
        hi4g, _ = _last_swing(a4, "H")
    else:
        atr4g = x4 = st4g = lo4g = hi4g = tr4g = np.array([])
    atr4, t_4h, st4 = _take(atr4g, pos4), np.nan_to_num(_take(x4, pos4)), np.nan_to_num(_take(st4g, pos4))
    swing_lo4, swing_hi4, tr4 = _take(lo4g, pos4), _take(hi4g, pos4), np.nan_to_num(_take(tr4g, pos4))
    atr4 = np.where(np.isnan(atr4), atr1 * 2.0, atr4)          # antes de tener 4h suficientes: ~2 ATR 1h
    tendencia = (t_4h + t_1h + st1 + st4) / 4.0
    # estructura
    tr1 = scan(a1h)["trend"].astype(float)
    tr1d = np.nan_to_num(_take(scan(ad)["trend"].astype(float), posd)) if len(ad["c"]) >= 8 else np.zeros(N)
    estructura = (tr1 + tr4 + tr1d) / 3.0
    # flujo (CVD 4h)
    v = _arr(a1h, "v") if "v" in a1h else np.zeros(N)
    bv = _arr(a1h, "bv") if "bv" in a1h else np.zeros(N)
    cs = lambda x: np.concatenate(([0.0], np.cumsum(x)))
    sv, sbv = cs(v), cs(bv)
    v4 = np.full(N, np.nan)
    b4 = np.full(N, np.nan)
    if N >= 4:
        v4[3:] = sv[4:] - sv[:-4]
        b4[3:] = sbv[4:] - sbv[:-4]
    with np.errstate(divide="ignore", invalid="ignore"):
        imb = np.where((v4 > 0) & (b4 > 0), (2 * b4 - v4) / v4, np.nan)   # sin bv (=0) => sin dato, no "todo venta"
    flujo = np.tanh(np.nan_to_num(imb) / p["flow_scale"])
    # régimen
    reg = classify_series({"c": c})["code"]
    mult = np.where(reg >= 2, 1.0, p["lateral_mult"])
    raw = (WEIGHTS["momentum"] * momentum + WEIGHTS["tendencia"] * tendencia
           + WEIGHTS["estructura"] * estructura + WEIGHTS["flujo"] * flujo)
    score = np.clip(raw * mult, -1.0, 1.0)
    score[np.isnan(sig)] = 0.0
    return {"score": score, "momentum": momentum, "tendencia": tendencia, "estructura": estructura, "flujo": flujo,
            "mult": mult, "regime": reg, "atr4": atr4, "swing_lo4": swing_lo4, "swing_hi4": swing_hi4,
            "r24": rk.get(24, nan), "r72": rk.get(72, nan), "r168": rk.get(168, nan), "z168": z168, "flow_imb": imb,
            "st1": st1, "st4": st4, "tr1": tr1, "tr4": tr4, "tr1d": tr1d, "c": c}


def row_at(s: dict, i: int) -> dict:
    return {k: (float(v[i]) if np.ndim(v) else v) for k, v in s.items()}


# ----------------------------------------------------------------------------- máquina de estados
def new_state() -> dict:
    return {"dir": 0, "since_ms": None, "start_price": None, "invalidation": None, "initial": True,
            "last_lo4": None, "last_hi4": None, "extreme": None, "event": None}


def _inv_level(d: int, px: float, row: dict, p: dict) -> float | None:
    if d == 0:
        return None
    atr = row.get("atr4")
    if atr is None or not (atr == atr) or atr <= 0:
        atr = px * 0.01
    sw = row.get("swing_lo4") if d > 0 else row.get("swing_hi4")
    ok = sw is not None and sw == sw and (sw < px if d > 0 else sw > px)
    dist = abs(px - sw) if ok else p["inv_default_atr"] * atr
    dist = min(max(dist, p["inv_min_atr"] * atr), p["inv_max_atr"] * atr)
    return float(px - d * dist)


def _transition(st: dict, t_ms: int, score: float, px: float, row: dict, p: dict) -> bool:
    """Un paso (cierre de vela de 15 m). Modifica st; devuelve True si cambió la dirección."""
    d = st["dir"]
    inv = st["invalidation"]
    st["event"] = None
    dwell_ok = st["initial"] or st["since_ms"] is None or t_ms - st["since_ms"] >= p["min_dwell_ms"]
    invalid = d != 0 and inv is not None and ((d > 0 and px < inv) or (d < 0 and px > inv))
    if invalid:
        new = -d if score * -d >= p["enter"] else 0
        st["event"] = "invalidacion"
    elif not dwell_ok:
        new = d
    elif d == 0:
        new = 1 if score >= p["enter"] else (-1 if score <= -p["enter"] else 0)
    elif score * d <= -p["enter"]:
        new = -d
    elif score * d < p["exit"]:
        new = 0
    else:
        new = d
    if new != d:
        st.update(dir=new, since_ms=int(t_ms), start_price=float(px), invalidation=_inv_level(new, px, row, p),
                  initial=False, last_lo4=row.get("swing_lo4"), last_hi4=row.get("swing_hi4"), extreme=float(px))
        return True
    if st["since_ms"] is None:
        st["since_ms"] = int(t_ms)
        st["start_price"] = float(px)
    if d != 0 and inv is not None:      # arrastre a favor (nunca en contra)
        atr = row.get("atr4")
        atr = atr if atr is not None and atr == atr and atr > 0 else px * 0.01
        # (a) salida "chandelier" (LeBeau): mejor cierre desde la entrada -/+ inv_max_atr x ATR 4h
        ext = st.get("extreme") or st["start_price"]
        ext = max(ext, px) if d > 0 else min(ext, px)
        st["extreme"] = ext
        ch = ext - d * p["inv_max_atr"] * atr
        if (d > 0 and inv < ch < px) or (d < 0 and px < ch < inv):
            st["invalidation"] = inv = float(ch)
        # (b) swing 4h NUEVO a favor, separado al menos 0.5 ATR del precio
        key, sw = ("last_lo4", row.get("swing_lo4")) if d > 0 else ("last_hi4", row.get("swing_hi4"))
        if sw is not None and sw == sw and sw != st[key]:
            st[key] = sw
            if d > 0 and inv < sw < px - 0.5 * atr:
                st["invalidation"] = float(sw)
            elif d < 0 and px + 0.5 * atr < sw < inv:
                st["invalidation"] = float(sw)
    return False


def run_path(s1h: dict, t1h: np.ndarray, step_t: np.ndarray, step_px: np.ndarray, params: dict | None = None):
    """Recorre la máquina de estados en cada cierre de 15 m (step_t = hora de CIERRE de cada vela de 15 m, step_px su
    cierre). Usa la última vela 1h cerrada en ese instante. Devuelve (dir por paso, lista de cambios)."""
    p = {**PARAMS, **(params or {})}
    close1h = t1h.astype(np.int64) + H_MS
    idx = np.searchsorted(close1h, step_t, side="right") - 1
    st = new_state()
    dirs = np.zeros(len(step_t), dtype=int)
    changes: list[dict] = []
    keys = ("score", "atr4", "swing_lo4", "swing_hi4")
    for j in range(len(step_t)):
        i = idx[j]
        if i < 0:
            continue
        row = {k: float(s1h[k][i]) for k in keys}
        if _transition(st, int(step_t[j]), row["score"], float(step_px[j]), row, p):
            changes.append({"t": int(step_t[j]), "dir": st["dir"], "price": float(step_px[j]),
                            "score": round(row["score"], 3), "event": st["event"]})
        dirs[j] = st["dir"]
    return dirs, changes


# ----------------------------------------------------------------------------- razones
def _pct(x: float) -> str:
    return f"{x * 100:+.1f} %"


def _reasons(row: dict, d: int, st: dict) -> list[str]:
    tf = lambda x: "alcista" if x > 0 else ("bajista" if x < 0 else "lateral")
    items = []   # (contribución firmada, texto)
    r7 = row.get("r168")
    if r7 == r7 and r7 is not None:
        items.append((WEIGHTS["momentum"] * row["momentum"],
                      f"Momentum: 7 días {_pct(math.expm1(r7))}, 3 días {_pct(math.expm1(row['r72']))} "
                      f"({row['z168']:+.1f} veces su volatilidad normal)" if row["r72"] == row["r72"] else
                      f"Momentum 7 días {_pct(math.expm1(r7))}"))
    items.append((WEIGHTS["tendencia"] * row["tendencia"],
                  f"Tendencia {tf(row['tendencia'])}: Supertrend 1h {tf(row['st1'])}, 4h {tf(row['st4'])}"))
    trs = {"1h": row["tr1"], "4h": row["tr4"], "1d": row["tr1d"]}
    items.append((WEIGHTS["estructura"] * row["estructura"],
                  "Estructura de máximos/mínimos: " + ", ".join(f"{k} {tf(v)}" for k, v in trs.items())))
    fi = row.get("flow_imb")
    if fi is not None and fi == fi:
        items.append((WEIGHTS["flujo"] * row["flujo"],
                      f"Flujo 4h: {'compras' if fi > 0 else 'ventas'} agresivas netas ({_pct(fi)} del volumen)"))
    out: list[str] = []
    if st.get("event") == "invalidacion":
        out.append("El precio cruzó el nivel de invalidación del sesgo anterior")
    if d != 0:
        pro = sorted((x for x in items if x[0] * d > 0), key=lambda x: -abs(x[0]))
        out += [x[1] for x in pro]
    else:
        out.append(f"Señales mixtas o débiles (puntaje {row['score']:+.2f}; se necesita ±{PARAMS['enter']:.2f})")
        out += [x[1] for x in sorted(items, key=lambda x: -abs(x[0]))]
    if row["mult"] < 1 and len(out) < 3:
        out.append(f"Mercado en régimen {regime_name(int(row['regime']))}: señal atenuada")
    return out[:3]


def _warnings(d: int, px: float, series_by_tf: dict, extras: dict | None, now_ms: int) -> list[str]:
    """Avisos SIN peso en el puntaje (hipótesis no validadas)."""
    out: list[str] = []
    a1m = series_by_tf.get("1m")
    if d != 0 and a1m is not None and len(a1m.get("c", ())):
        try:
            from .levels import key_levels, nearest
            kl = key_levels(a1m, now_ms)
            lv = nearest(kl, px, "above" if d > 0 else "below", 0.001, 0.5)
            if lv and abs(lv["price"] / px - 1) <= 0.005:
                out.append(f"{'Resistencia' if d > 0 else 'Soporte'} cercana: {lv['label']} "
                           f"{lv['price']:,.0f} ({_pct(lv['price'] / px - 1)})")
        except Exception:      # niveles son solo contexto: nunca bloquean el sesgo
            pass
    if extras and d != 0:
        f = extras.get("funding")
        if f is not None and abs(f) >= 0.0005 and np.sign(f) == d:
            out.append(f"Funding extremo a favor del {DIR_NAME[d]} ({f * 100:.3f} %/8h): mucha gente del mismo lado")
        for k, name in (("ls_z", "relación long/short"), ("basis_z", "basis")):
            z = extras.get(k)
            if z is not None and abs(z) >= 2.5 and np.sign(z) == d:
                out.append(f"{name.capitalize()} en extremo ({z:+.1f} σ) del lado del {DIR_NAME[d]}: riesgo de barrida")
    return out


# ----------------------------------------------------------------------------- API en vivo
class DirectionBias:
    """Uso: b = DirectionBias(); b.update(now_ms, {"1h": arrays_1h, "15m": arrays_15m, "1m": arrays_1m}, extras).
    "1h" es obligatorio (>= 30 días para calidad plena); "15m" da el precio de cierre para invalidación (si falta se
    usa el cierre 1h); "1m" solo para avisos de niveles. Persistencia: to_dict()/from_dict()."""

    def __init__(self, params: dict | None = None):
        self.p = {**PARAMS, **(params or {})}
        self.st = new_state()
        self.changes: list[dict] = []
        self._last_step: int | None = None
        self._cache_t: float | None = None
        self._row: dict | None = None
        self._out: dict | None = None

    def to_dict(self) -> dict:
        return {"st": dict(self.st), "changes": list(self.changes), "last_step": self._last_step}

    @classmethod
    def from_dict(cls, d: dict, params: dict | None = None) -> "DirectionBias":
        b = cls(params)
        b.st.update(d.get("st", {}))
        b.changes = list(d.get("changes", []))
        b._last_step = d.get("last_step")
        return b

    def update(self, now_ms: int, series_by_tf: dict, extras: dict | None = None) -> dict:
        now_ms = int(now_ms)
        step = now_ms // self.p["step_ms"]
        if self._out is not None and step == self._last_step:
            return self._out                                  # como mucho una evaluación por vela de 15 m
        step_close = step * self.p["step_ms"]                 # cierre de la última vela de 15 m
        a1h = _closed(series_by_tf["1h"], H_MS, step_close)
        if self.p["max_1h"] and len(a1h["c"]) > self.p["max_1h"]:
            a1h = {k: v[-self.p["max_1h"]:] for k, v in a1h.items()}
        if len(a1h["c"]) == 0:
            return {"dir": DIR_NAME[0], "dir_code": 0, "score": 0.0, "since_ms": None, "start_price": None,
                    "invalidation": None, "reasons": ["Sin velas de 1h suficientes"], "avisos": [], "changes_7d": 0}
        t_last = float(a1h["t"][-1])
        if t_last != self._cache_t:
            self._row = row_at(score_series(a1h, self.p), len(a1h["c"]) - 1)
            self._cache_t = t_last
        row = self._row
        px = row["c"]
        a15 = series_by_tf.get("15m")
        if a15 is not None and len(a15.get("c", ())):
            c15 = _closed(a15, M15_MS, step_close)
            if len(c15["c"]) and c15["t"][-1] + M15_MS >= t_last + H_MS:   # no más vieja que el cierre 1h
                px = float(c15["c"][-1])
        if _transition(self.st, step_close, row["score"], px, row, self.p):
            self.changes.append({"t": step_close, "dir": self.st["dir"], "price": px,
                                 "score": round(row["score"], 3), "event": self.st["event"]})
        self._last_step = step
        d = self.st["dir"]
        self._out = {"dir": DIR_NAME[d], "dir_code": d, "score": round(row["score"], 3),
                     "since_ms": self.st["since_ms"], "start_price": self.st["start_price"],
                     "invalidation": self.st["invalidation"], "reasons": _reasons(row, d, self.st),
                     "avisos": _warnings(d, px, series_by_tf, extras, step_close),
                     "changes_7d": sum(1 for c in self.changes if c["t"] >= step_close - WEEK_MS),
                     "componentes": {k: round(row[k], 3) for k in WEIGHTS}}
        return self._out


# ----------------------------------------------------------------------------- evaluación honesta
def _bars(b) -> dict[str, np.ndarray]:
    if isinstance(b, dict):
        return {k: np.asarray(b[k], dtype=float) for k in ("t", "h", "l", "c")}
    return {"t": np.array([x.t for x in b], float), "h": np.array([x.h for x in b], float),
            "l": np.array([x.l for x in b], float), "c": np.array([x.c for x in b], float)}


def evaluate_changes(changes: list[dict], bars, horizons: dict | None = None, target: float = 0.01) -> list[dict]:
    """Para cada cambio a LONG/SHORT ({t, dir, price}): por horizonte (4h/24h/72h) retorno a favor al cierre del
    horizonte, MFE/MAE y acierto = tocó +target a favor ANTES que -target en contra (True/False; None si ninguno o
    datos incompletos; "ambiguo" si ambos en la misma vela). Usa velas con apertura >= t (cualquier temporalidad;
    1m recomendado: con velas mayores sube la proporción de ambiguos). Cambios a SIN VENTAJA se omiten."""
    hz = horizons or HORIZONS_MS
    B = _bars(bars)
    t = B["t"]
    tf = float(np.median(np.diff(t))) if len(t) > 1 else 60_000.0
    out = []
    for ch in changes:
        d = int(ch["dir"]) if not isinstance(ch["dir"], str) else {v: k for k, v in DIR_NAME.items()}[ch["dir"]]
        if d == 0:
            continue
        t0, P = int(ch["t"]), float(ch["price"])
        res = {"t": t0, "dir": d, "price": P}
        for name, H in hz.items():
            lo = np.searchsorted(t, t0, side="left")
            hi = np.searchsorted(t, t0 + H - tf, side="right")    # velas que cierran <= t0 + H
            complete = hi > lo and t[hi - 1] + tf >= t0 + H and len(t) > 0
            h, l, c = B["h"][lo:hi], B["l"][lo:hi], B["c"][lo:hi]
            r = {"completo": bool(complete)}
            if hi > lo:
                if d > 0:
                    fav, adv = h / P - 1, l / P - 1
                else:
                    fav, adv = 1 - l / P, 1 - h / P
                r["mfe"] = float(fav.max())
                r["mae"] = float(adv.min())
                r["ret"] = float(d * (c[-1] / P - 1)) if complete else None
                hf = np.nonzero(fav >= target)[0]
                ha = np.nonzero(adv <= -target)[0]
                f0 = hf[0] if len(hf) else None
                a0 = ha[0] if len(ha) else None
                if f0 is not None and (a0 is None or f0 < a0):
                    r["acierto"] = True
                elif a0 is not None and (f0 is None or a0 < f0):
                    r["acierto"] = False
                elif f0 is not None and f0 == a0:
                    r["acierto"] = "ambiguo"
                else:
                    r["acierto"] = None
            else:
                r.update(mfe=None, mae=None, ret=None, acierto=None)
            res[name] = r
        out.append(res)
    return out


def _wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n == 0:
        return None
    ph = k / n
    den = 1 + z * z / n
    mid = (ph + z * z / (2 * n)) / den
    half = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / den
    return round(mid - half, 4), round(mid + half, 4)


def bias_stats(evals: list[dict], horizons: tuple[str, ...] = tuple(HORIZONS_MS)) -> dict:
    """Estadísticas por horizonte y dirección: n, aciertos, fallos, sin resolver, ambiguos, tasa (resueltos) con IC95
    de Wilson, retorno medio a favor, MFE/MAE medios."""
    out = {}
    for hname in horizons:
        blk = {}
        for lab, sel in (("todos", None), ("LONG", 1), ("SHORT", -1)):
            rs = [e[hname] for e in evals if hname in e and (sel is None or e["dir"] == sel)]
            win = sum(1 for r in rs if r.get("acierto") is True)
            loss = sum(1 for r in rs if r.get("acierto") is False)
            amb = sum(1 for r in rs if r.get("acierto") == "ambiguo")
            rets = [r["ret"] for r in rs if r.get("ret") is not None]
            mfe = [r["mfe"] for r in rs if r.get("mfe") is not None]
            mae = [r["mae"] for r in rs if r.get("mae") is not None]
            blk[lab] = {"n": len(rs), "aciertos": win, "fallos": loss, "ambiguos": amb,
                        "sin_resolver": len(rs) - win - loss - amb,
                        "tasa_acierto": round(win / (win + loss), 4) if win + loss else None,
                        "ic95": _wilson(win, win + loss),
                        "ret_medio": round(float(np.mean(rets)), 5) if rets else None,
                        "mfe_medio": round(float(np.mean(mfe)), 5) if mfe else None,
                        "mae_medio": round(float(np.mean(mae)), 5) if mae else None}
        out[hname] = blk
    return out


# ----------------------------------------------------------------------------- proyección para la gráfica
PROJ = {"weeks": 8, "target_atr": 2.0, "min_pct": 0.01, "max_pct": 5.0 / 100, "zone_atr": 0.25, "min_strength": 0.5}


def _emp_quantiles(c1h: np.ndarray, k: int, n_bars: int) -> dict | None:
    """Cuantiles empíricos causales del retorno log a k horas (ventanas solapadas) en las últimas n_bars velas 1h."""
    lc = np.log(c1h[-(n_bars + k):])
    if len(lc) <= k + 50:
        return None
    r = lc[k:] - lc[:-k]
    q = np.percentile(r, [2.5, 10, 50, 90, 97.5])
    return dict(zip(("p2_5", "p10", "p50", "p90", "p97_5"), (float(x) for x in q)))


def projection(state: dict, series_by_tf: dict, volmodel: dict | None = None, now_ms: int | None = None,
               params: dict | None = None) -> dict:
    """Datos para dibujar la "predicción" en la gráfica (solo velas cerradas a now_ms).

    state: salida de DirectionBias.update (o dict con dir/dir_code e invalidation).
    - objetivo (si LONG/SHORT): nivel fuerte (levels.key_levels, fuerza >= 0.5, requiere "1m") en la dirección a
      1-5 % del precio; si no hay, target_atr x ATR 4h limitado a 1-5 %. Zona = objetivo ± 0.25 ATR 4h.
    - cono a +1..24 h: si `volmodel` (dict de data/volmodel.json) está validado y volmodel.forecast admite el
      horizonte, sus bandas 80/95 %; volmodel hoy solo cubre 5m/15m/1h => en la práctica se usan cuantiles
      EMPÍRICOS causales de retornos a k horas de las últimas 8 semanas (validado=False: rango histórico, no pronóstico).
    - linea_central: trayectoria ILUSTRATIVA del precio al objetivo en 24 h (plana si SIN VENTAJA); no es un
      pronóstico de tiempo ni de probabilidad.
    Devuelve puntos (t_ms, precio)."""
    q = {**PROJ, **(params or {})}
    a1h = series_by_tf["1h"]
    now_ms = int(now_ms if now_ms is not None else (np.asarray(a1h["t"], float)[-1] + H_MS))
    c1 = _closed(a1h, H_MS, now_ms)
    if len(c1["c"]) < 60:
        return {"disponible": False, "motivo": "Sin velas de 1h suficientes"}
    px = float(c1["c"][-1])
    a15 = series_by_tf.get("15m")
    if a15 is not None and len(a15.get("c", ())):
        c15 = _closed(a15, M15_MS, now_ms)
        if len(c15["c"]) and c15["t"][-1] + M15_MS >= c1["t"][-1] + H_MS:
            px = float(c15["c"][-1])
    d = state.get("dir_code")
    if d is None:
        d = {v: k for k, v in DIR_NAME.items()}.get(state.get("dir"), 0)
    a4, _ = htf_aligned(c1, 4)
    atr4 = float(ind.atr(a4["h"], a4["l"], a4["c"], 14)[-1]) if len(a4["c"]) >= 15 else float("nan")
    if not atr4 == atr4:
        atr4 = float(ind.atr(c1["h"], c1["l"], c1["c"], 14)[-1]) * 2.0
    target = None
    if d:
        lo_p, hi_p = q["min_pct"], q["max_pct"]
        a1m = series_by_tf.get("1m")
        if a1m is not None and len(a1m.get("c", ())):
            try:
                from .levels import key_levels
                lv = key_levels(a1m, now_ms)["levels"]
                cand = [x for x in lv if x["strength"] >= q["min_strength"] and lo_p <= d * (x["price"] / px - 1) <= hi_p]
                if cand:
                    x = min(cand, key=lambda x: abs(x["price"] - px))
                    target = {"price": float(x["price"]), "origen": f"nivel: {x['label']}"}
            except Exception:
                target = None
        if target is None:
            dist = min(max(q["target_atr"] * atr4 / px, lo_p), hi_p)
            target = {"price": px * (1 + d * dist), "origen": f"{q['target_atr']:g} x ATR 4h (limitado a 1-5 %)"}
        target["lo"] = target["price"] - q["zone_atr"] * atr4
        target["hi"] = target["price"] + q["zone_atr"] * atr4
        target["dist_pct"] = round(d * (target["price"] / px - 1) * 100, 2)
    # cono
    t0 = int(now_ms)
    n_bars = int(q["weeks"] * 7 * 24)
    fuente, validado = f"cuantiles empíricos de {q['weeks']} semanas (no validado)", False
    vm = {}
    if volmodel and series_by_tf.get("1m") is not None:
        try:
            from .volmodel import forecast
            for hn in ("4h", "24h"):
                fc = forecast(series_by_tf["1m"], volmodel, hn)
                if fc:
                    vm[hn] = fc
        except Exception:              # horizonte no soportado o modelo no validado => empírico
            vm = {}
    if len(vm) == 2:
        fuente, validado = "volmodel (validado)", True
    bands = {"80": {"lo": [], "hi": []}, "95": {"lo": [], "hi": []}}
    cono = {}
    for k in range(1, 25):
        t = t0 + k * H_MS
        hn = {4: "4h", 24: "24h"}.get(k)
        if validado:
            H = 4 if k <= 4 else 24
            fc = vm["4h" if k <= 4 else "24h"]
            sc = math.sqrt(k / H)
            l80, u80 = (x / 100 * sc for x in fc["band80"])
            l95, u95 = (x / 100 * sc for x in fc["band95"])
            qq = {"p2_5": -abs(l95), "p10": -abs(l80), "p50": 0.0, "p90": abs(u80), "p97_5": abs(u95)}
        else:
            qq = _emp_quantiles(c1["c"], k, n_bars)
            if qq is None:
                continue
        bands["80"]["lo"].append((t, px * math.exp(qq["p10"])))
        bands["80"]["hi"].append((t, px * math.exp(qq["p90"])))
        bands["95"]["lo"].append((t, px * math.exp(qq["p2_5"])))
        bands["95"]["hi"].append((t, px * math.exp(qq["p97_5"])))
        if hn:
            cono[hn] = {kk: round(px * math.exp(v), 2) for kk, v in qq.items()}
    end = target["price"] if target else px
    central = [(t0 + k * H_MS, px + (end - px) * k / 24) for k in range(0, 25)]
    return {"disponible": True, "dir": DIR_NAME[int(d)], "dir_code": int(d), "t0": t0, "price": px,
            "atr4": atr4, "target": target, "invalidation": state.get("invalidation"),
            "linea_central": central, "bandas": bands, "cono": cono,
            "fuente_bandas": fuente, "validado": validado,
            "nota": "Línea central ilustrativa hacia el objetivo; las bandas son rango histórico, no probabilidad del sesgo."}
