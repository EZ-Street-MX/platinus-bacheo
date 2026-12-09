"""¿Los niveles clave de `levels.key_levels` hacen reaccionar al precio más que niveles al azar? (docs/research/niveles.md)

Diseño pre-registrado en niveles.md. Todo causal: los niveles de la foto en T usan solo velas 1m cerradas <= T y ATR15m
de velas 15m cerradas <= T; el primer toque se busca en (T, T+ventana]; el resultado se mide después del toque.
Uso: python3 -m btcintel.research.levels_bt [--step-min 60] [--symbols BTCUSDT ETHUSDT]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from .. import levels as L
from ..config import ROOT

MIN = 60_000
M15 = 15 * MIN
X_ATR = 0.5        # rebote: se aleja >= X ATR del nivel en contra del cruce
Y_ATR = 0.5        # ruptura: cruza >= Y ATR más allá del nivel
H_MIN = 1440       # horizonte de resolución tras el toque (1m)
DMIN, DMAX = 0.25, 3.0   # distancia nivel-precio en ATR15m admitida
PAUSE_ATR = 0.1
PAUSE_MIN = 60
WIN_DAYS = 36      # historia 1m pasada que necesita key_levels (mes en curso + 7d)


# ----------------------------------------------------------------------------- datos
def load_arrays(symbol: str, months: list[str] | None = None) -> dict:
    cache = ROOT / "data" / "hist" / f"levels_bt_{symbol}.npz"
    if months is None and cache.exists():
        z = np.load(cache)
        return {k: z[k] for k in z.files}
    from ..backtest.data import CACHE, load_klines
    if months is None:
        files = sorted((CACHE / "klines" / "1m").glob(f"{symbol}-1m-*.zip"))
        months = [f.stem.split("-1m-")[1] for f in files]
    bars = load_klines(symbol, "1m", months)
    a = {k: np.array([getattr(b, k) for b in bars], float) for k in ("t", "o", "h", "l", "c", "v")}
    if months is not None and not (ROOT / "data" / "hist").exists():
        return a
    np.savez(cache, **a)
    return a


def atr15(a: dict, n: int = 14) -> tuple[np.ndarray, np.ndarray]:
    """(t_cierre_15m, ATR_n) con rango verdadero simple (media móvil); índice i usa solo velas 15m <= i."""
    t = a["t"]
    g = (t // M15).astype(np.int64)
    first = np.flatnonzero(np.r_[True, g[1:] != g[:-1]])
    last = np.r_[first[1:], len(t)] - 1
    cnt = last - first + 1
    ok = cnt == 15                       # solo velas 15m completas
    first, last = first[ok], last[ok]
    h = np.array([a["h"][f:l + 1].max() for f, l in zip(first, last)])
    lo = np.array([a["l"][f:l + 1].min() for f, l in zip(first, last)])
    c = a["c"][last]
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - lo, np.maximum(np.abs(h - pc), np.abs(lo - pc)))
    cs = np.cumsum(np.r_[0.0, tr])
    atr = np.full(len(tr), np.nan)
    atr[n - 1:] = (cs[n:] - cs[:-n]) / n
    t_close = (g[first] + 1) * M15
    return t_close.astype(np.int64), atr


# ----------------------------------------------------------------------------- resultado de un toque
def outcome(h: np.ndarray, l: np.ndarray, c: np.ndarray, k: int, level: float, above: bool, atr: float,
            x: float = X_ATR, y: float = Y_ATR, horizon: int = H_MIN) -> tuple[int, float]:
    """Desde la vela k (la que toca el nivel). above=True: nivel por encima del precio previo (resistencia).
    Devuelve (+1 rebote, -1 ruptura, 0 sin resolver en `horizon`; fracción de minutos 'cerca' del nivel en PAUSE_MIN).
    Si la misma vela cumple ambos, se cuenta como ruptura (pesimista para el nivel). La vela k solo aporta el cruce."""
    e = min(len(h), k + 1 + horizon)
    hh, ll = h[k + 1:e], l[k + 1:e]
    if above:
        away, thru = ll <= level - x * atr, hh >= level + y * atr
    else:
        away, thru = hh >= level + x * atr, ll <= level - y * atr
    ia = int(np.argmax(away)) if away.any() else 10**9
    it = int(np.argmax(thru)) if thru.any() else 10**9
    res = 0 if ia == it == 10**9 else (1 if ia < it else -1)
    # la vela k que toca puede ya haberse ido más allá del nivel en la misma vela: ruptura inmediata
    if (above and h[k] >= level + y * atr) or ((not above) and l[k] <= level - y * atr):
        res = -1
    p = slice(k + 1, min(len(h), k + 1 + PAUSE_MIN))
    near = (np.abs(c[p] - level) <= PAUSE_ATR * atr)
    return res, float(near.mean()) if near.size else float("nan")


def first_touch(h: np.ndarray, l: np.ndarray, i0: int, i1: int, level: float, above: bool) -> int | None:
    """Primer índice en [i0, i1) cuya vela toca el nivel (h>=level si above, l<=level si no)."""
    seg = (h[i0:i1] >= level) if above else (l[i0:i1] <= level)
    return i0 + int(np.argmax(seg)) if seg.size and seg.any() else None


# ----------------------------------------------------------------------------- eventos
def build_events(a: dict, step_min: int = 60, seed: int = 7, t_from: int | None = None, t_to: int | None = None) -> list[dict]:
    """Un evento por (nivel real, primer toque) y su control pareado (misma distancia en ATR, lado al azar, fuerza/fuente del par)."""
    rng = np.random.default_rng(seed)
    t, h, l, c = a["t"], a["h"], a["l"], a["c"]
    tc, atr = atr15(a)
    step_ms = step_min * MIN
    snaps = tc[(tc % step_ms == 0) & ~np.isnan(atr)]
    if t_from is not None:
        snaps = snaps[snaps >= t_from]
    if t_to is not None:
        snaps = snaps[snaps < t_to]
    atr_at = dict(zip(tc.tolist(), atr.tolist()))
    ev, seen = [], set()
    for T in snaps.tolist():
        i1 = int(np.searchsorted(t, T))            # primera vela con apertura >= T (aún no conocida en T)
        i0 = int(np.searchsorted(t, T - WIN_DAYS * L.DAY_MS))
        if i1 < 1000 or i1 + step_min >= len(t):
            continue
        w = {k: a[k][i0:i1] for k in ("t", "o", "h", "l", "c", "v")}
        p0, at = float(c[i1 - 1]), atr_at[T]
        if t[i1] != T:                             # hueco en datos
            continue
        shift = float(rng.uniform(0.3, 1.0)) * (1 if rng.integers(2) else -1)   # control 2: mismo conjunto, desplazado
        for lv in L.key_levels(w, T)["levels"]:
            d = (lv["price"] - p0) / at
            if not (DMIN <= abs(d) <= DMAX):
                continue
            above = d > 0
            k = first_touch(h, l, i1, i1 + step_min, lv["price"], above)
            if k is None:
                continue
            key = (round(lv["price"], 2), k)
            if key in seen:
                continue
            seen.add(key)
            res, pz = outcome(h, l, c, k, lv["price"], above, at)
            ca = bool(rng.integers(2))                              # control: misma |distancia|, lado al azar
            cl = p0 + (abs(d) if ca else -abs(d)) * at
            kc = first_touch(h, l, i1, i1 + step_min, cl, ca)
            cres, cpz = (None, None) if kc is None else outcome(h, l, c, kc, cl, ca, at)
            c2 = lv["price"] + shift * at                               # conserva agrupamiento/densidad de los niveles
            kc2 = first_touch(h, l, i1, i1 + step_min, c2, c2 > p0)
            cres2 = None if kc2 is None else outcome(h, l, c, kc2, c2, c2 > p0, at)[0]
            ev.append({"cres2": cres2, "T": T, "day": T // L.DAY_MS, "kind": lv["kind"], "strength": lv["strength"], "d": abs(d),
                       "res": res, "pause": pz, "cres": cres, "cpause": cpz})
    return ev


# ----------------------------------------------------------------------------- estadística
def _rate(r: np.ndarray) -> float:
    n = (r != 0).sum()
    return float((r == 1).sum() / n) if n else float("nan")


def paired_diff(ev: list[dict], n_boot: int = 2000, seed: int = 11, ctrl: str = "cres") -> dict:
    """Diferencia tasa de rebote real - control (entre eventos resueltos) con bootstrap por bloques de día.
    El control solo cuenta si tocó; real y control se comparan como tasas independientes (n distinto)."""
    if not ev:
        return {"n_real": 0, "n_ctrl": 0}
    r = np.array([e["res"] for e in ev])
    cr = np.array([e[ctrl] if e[ctrl] is not None else 0 for e in ev])
    days = np.array([e["day"] for e in ev])
    pz = np.array([e["pause"] for e in ev], float)
    cpz = np.array([e["cpause"] if (e["cpause"] is not None and ctrl == "cres") else np.nan for e in ev], float)
    ud, inv = np.unique(days, return_inverse=True)
    # sumas por día para bootstrap rápido
    def agg(x, val):
        return np.bincount(inv, weights=(x == val).astype(float), minlength=len(ud))
    rb, br = agg(r, 1), agg(r, -1)
    crb, cbr = agg(cr, 1), agg(cr, -1)
    ps, pn = np.bincount(inv, weights=np.nan_to_num(pz), minlength=len(ud)), np.bincount(inv, weights=~np.isnan(pz), minlength=len(ud))
    cps, cpn = np.bincount(inv, weights=np.nan_to_num(cpz), minlength=len(ud)), np.bincount(inv, weights=~np.isnan(cpz), minlength=len(ud))

    def stat(idx):
        a1, a2, b1, b2 = rb[idx].sum(), br[idx].sum(), crb[idx].sum(), cbr[idx].sum()
        if a1 + a2 == 0 or b1 + b2 == 0:
            return float("nan"), float("nan"), float("nan")
        return a1 / (a1 + a2) - b1 / (b1 + b2), a1 / (a1 + a2), (ps[idx].sum() / max(pn[idx].sum(), 1) - cps[idx].sum() / max(cpn[idx].sum(), 1))
    full = np.arange(len(ud))
    d0, rate_r, dp0 = stat(full)
    rng = np.random.default_rng(seed)
    bs = np.array([stat(rng.integers(0, len(ud), len(ud))) for _ in range(n_boot)])
    ok = ~np.isnan(bs[:, 0])
    dd = bs[ok, 0]
    # p bilateral por bootstrap centrado (H0: diferencia 0)
    p = float(min(1.0, 2 * min((dd <= 0).mean(), (dd >= 0).mean()))) if len(dd) else float("nan")
    p = max(p, 1.0 / (len(dd) + 1)) if len(dd) else p
    return {"n_real": int((r != 0).sum()), "n_ctrl": int((cr != 0).sum()), "rebote_real": rate_r,
            "rebote_ctrl": rate_r - d0, "diff": d0, "ic95": [float(np.percentile(dd, 2.5)), float(np.percentile(dd, 97.5))],
            "p": p, "pausa_diff": dp0, "n_sin_resolver": int((r == 0).sum())}


def terciles(ev: list[dict]) -> tuple[float, float]:
    s = np.array([e["strength"] for e in ev])
    return float(np.quantile(s, 1 / 3)), float(np.quantile(s, 2 / 3))


def subsets(ev: list[dict]) -> dict[str, list[dict]]:
    q1, q2 = terciles(ev)
    out = {"todos": ev,
           "fuerza_alta": [e for e in ev if e["strength"] >= q2],
           "fuerza_media": [e for e in ev if q1 < e["strength"] < q2],
           "fuerza_baja": [e for e in ev if e["strength"] <= q1],
           "solo_redondos": [e for e in ev if e["kind"] == "round"]}
    for k in sorted({e["kind"] for e in ev}):
        out[f"fuente:{k}"] = [e for e in ev if e["kind"] == k]
    out["_terciles"] = [q1, q2]  # type: ignore[assignment]
    return out


def run(symbols: list[str], step_min: int = 60, n_boot: int = 2000, **kw) -> dict:
    res = {}
    for s in symbols:
        a = load_arrays(s)
        ev = build_events(a, step_min, **kw)
        sub = subsets(ev)
        r = {"n_eventos": len(ev), "terciles": sub.pop("_terciles"), "global": {k: paired_diff(v, n_boot) for k, v in sub.items()},
             "global_ctrl_desplazado": {k: paired_diff(v, n_boot, ctrl="cres2") for k, v in sub.items()}}
        years = sorted({int(e["T"] // (365.25 * L.DAY_MS)) + 1970 for e in ev})
        r["por_año"] = {str(y): {g: paired_diff([e for e in v if int(e["T"] // (365.25 * L.DAY_MS)) + 1970 == y], 500, ctrl=c)
                                  for g, v in sub.items() if g in ("todos", "fuerza_alta", "solo_redondos")}
                         for y in years for c in ("cres",)}
        res[s] = r
    return res


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--step-min", type=int, default=60)
    ap.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT"])
    ap.add_argument("--boot", type=int, default=2000)
    ap.add_argument("--out", default=None)
    ns = ap.parse_args(argv)
    r = run(ns.symbols, ns.step_min, ns.boot)
    txt = json.dumps(r, indent=1, ensure_ascii=False, default=float)
    if ns.out:
        Path(ns.out).write_text(txt)
    print(txt)


if __name__ == "__main__":
    main(sys.argv[1:])
