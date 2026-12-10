"""Niveles v2: ¿qué tipos de nivel "importan" por propiedades distintas del rebote? (pre-registro: docs/research/niveles_v2.md)

Propiedades por tipo frente a un nivel aleatorio emparejado (mismo lado, misma distancia en sigmas, misma hora, 1-7 días):
(a) imán = P(tocar en 60 min); (b) pausa = rango 15 min tras el toque (u_15); (c) continuación tras cierre 5m al otro lado;
(d) reacción = máx |precio - nivel| 30 min tras el toque (u_30). Bootstrap por bloques de día, Bonferroni (40 pruebas),
holdout = últimos 6 meses. Todo causal: niveles y sigma con velas 1m cerradas <= T.
Uso: python3 -m btcintel.research.levels_v2 [--symbol BTCUSDT] [--boot 2000] [--write]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from .. import levels as L
from .levels_bt import load_arrays

MIN = 60_000
H_MS = 3_600_000
DAY = L.DAY_MS
HOLDOUT = int(datetime(2026, 6, 1, tzinfo=timezone.utc).timestamp() * 1000)
DMIN, DMAX = 0.25, 2.0
SIG_N = 240
TOUCH_W = 60
PAUSE_W, REAC_W = 15, 30
BRK_W, CONT_W, CONT_U = 120, 120, 0.5
TIPOS = ["max_min_dia_ant", "max_min_semana", "apertura_dia", "apertura_semana", "redondo", "poc_dia_ant",
         "vah_val_dia_ant", "hvn_dia_ant", "swing_1h", "swing_4h"]
PROPS = ["iman", "pausa", "continuacion", "reaccion"]
GOOD = {"iman": 1, "pausa": -1, "continuacion": 1, "reaccion": 1}    # sentido en el que el nivel "importa"
ALPHA = 0.05 / (len(TIPOS) * len(PROPS))
PESO = 0.15
MIN_N_HOLD = 300
MIN_EFFECT = 0.10


# ----------------------------------------------------------------------------- referencias causales
def day_refs(a: dict) -> dict[int, dict]:
    """Por día UTC: índice de la primera vela, apertura, máx/mín y perfil de volumen (para usar al día siguiente)."""
    d = (a["t"] // DAY).astype(np.int64)
    starts = np.flatnonzero(np.r_[True, d[1:] != d[:-1]])
    ends = np.r_[starts[1:], len(d)]
    out = {}
    for s, e in zip(starts, ends):
        h, lo, v = a["h"][s:e], a["l"][s:e], a["v"][s:e]
        tick = max(1.0, round(float(a["c"][e - 1]) * 0.0001))
        pr = L.volume_profile(h, lo, v, tick) if e - s >= 600 else None
        out[int(d[s])] = {"i0": int(s), "open": float(a["o"][s]), "high": float(h.max()), "low": float(lo.min()),
                          "prof": pr, "full": e - s >= 1380}
    return out


def swings(a: dict, tf_min: int, n: int = 2) -> dict[str, np.ndarray]:
    """Fractales n=2 sobre velas completas de tf_min: precio y momento de confirmación (cierre de la vela j+n)."""
    g = (a["t"] // (tf_min * MIN)).astype(np.int64)
    s = np.flatnonzero(np.r_[True, g[1:] != g[:-1]])
    e = np.r_[s[1:], len(g)]
    ok = (e - s) == tf_min
    s, e = s[ok], e[ok]
    hh = np.array([a["h"][i:j].max() for i, j in zip(s, e)])
    ll = np.array([a["l"][i:j].min() for i, j in zip(s, e)])
    gs = g[s]
    out = {"hi_t": [], "hi_p": [], "lo_t": [], "lo_p": []}
    for j in range(n, len(hh) - n):
        if gs[j + n] - gs[j - n] != 2 * n:            # velas consecutivas
            continue
        tc = (gs[j + n] + 1) * tf_min * MIN
        if hh[j] == hh[j - n:j + n + 1].max() and hh[j] > hh[j - 1]:
            out["hi_t"].append(tc); out["hi_p"].append(hh[j])
        if ll[j] == ll[j - n:j + n + 1].min() and ll[j] < ll[j - 1]:
            out["lo_t"].append(tc); out["lo_p"].append(ll[j])
    return {k: np.asarray(v, float) for k, v in out.items()}


def _last_swings(sw: dict, T: int, win_ms: int, k: int = 3) -> list[float]:
    out = []
    for side in ("hi", "lo"):
        t, p = sw[f"{side}_t"], sw[f"{side}_p"]
        j = int(np.searchsorted(t, T, side="right"))
        sel = [q for tt, q in zip(t[max(0, j - k):j], p[max(0, j - k):j]) if tt >= T - win_ms]
        out += [float(q) for q in sel]
    return out


def levels_at(a: dict, i1: int, T: int, refs: dict, sw1: dict, sw4: dict, c0: float, u: float, rounds: bool) -> list[tuple[str, float]]:
    day = T // DAY
    out: list[tuple[str, float]] = []
    prev = refs.get(day - 1)
    if prev and prev["full"]:
        out += [("max_min_dia_ant", prev["high"]), ("max_min_dia_ant", prev["low"])]
        pr = prev["prof"]
        if pr:
            out += [("poc_dia_ant", pr["poc"]), ("vah_val_dia_ant", pr["vah"]), ("vah_val_dia_ant", pr["val"])]
            out += [("hvn_dia_ant", x) for x in pr["hvn"]]
    today = refs.get(day)
    if today and today["i0"] < i1:
        out.append(("apertura_dia", today["open"]))
    wd = day - (day + 3) % 7
    wk = refs.get(wd)
    if wk and wk["i0"] < i1:
        out.append(("apertura_semana", wk["open"]))
        out += [("max_min_semana", float(a["h"][wk["i0"]:i1].max())), ("max_min_semana", float(a["l"][wk["i0"]:i1].min()))]
    if rounds:
        lo, hi = c0 - DMAX * u, c0 + DMAX * u
        out += [("redondo", float(p)) for p in range(int(math.ceil(lo / 500)) * 500, int(hi) + 1, 500)]
    out += [("swing_1h", p) for p in _last_swings(sw1, T, 7 * DAY)]
    out += [("swing_4h", p) for p in _last_swings(sw4, T, 30 * DAY)]
    return out


# ----------------------------------------------------------------------------- métricas de un nivel en una foto
class Snap:
    __slots__ = ("i1", "T", "c0", "sig", "u", "cmax", "cmin", "i5")

    def __init__(self, a, i1, T, idx5):
        self.i1, self.T = i1, T
        self.c0 = float(a["c"][i1 - 1])
        r = np.diff(np.log(a["c"][i1 - SIG_N - 1:i1]))
        self.sig = float(r.std())
        self.u = self.c0 * self.sig * math.sqrt(60)
        self.cmax = np.maximum.accumulate(a["h"][i1:i1 + TOUCH_W])
        self.cmin = -np.minimum.accumulate(a["l"][i1:i1 + TOUCH_W])
        j0, j1 = np.searchsorted(idx5, [i1, i1 + BRK_W])
        self.i5 = idx5[j0:j1]


def metrics(a: dict, s: Snap, lv: float, above: bool, idx5: np.ndarray) -> tuple[float, float, float, float]:
    """(toca 0/1, pausa, continuación 1/0/nan, reacción); nan si no aplica."""
    h, lo, c = a["h"], a["l"], a["c"]
    k = int(np.searchsorted(s.cmax, lv)) if above else int(np.searchsorted(s.cmin, -lv))
    touch = 1.0 if k < TOUCH_W else 0.0
    pausa = reac = float("nan")
    if touch:
        ki = s.i1 + k
        u15 = s.c0 * s.sig * math.sqrt(PAUSE_W)
        pausa = float(h[ki + 1:ki + 1 + PAUSE_W].max() - lo[ki + 1:ki + 1 + PAUSE_W].min()) / u15
        u30 = s.c0 * s.sig * math.sqrt(REAC_W)
        reac = float(max((h[ki + 1:ki + 1 + REAC_W] - lv).max(), (lv - lo[ki + 1:ki + 1 + REAC_W]).max())) / u30
    cont = float("nan")
    cl = c[s.i5]
    br = np.flatnonzero(cl > lv) if above else np.flatnonzero(cl < lv)
    if br.size:
        j = int(s.i5[br[0]])
        e = j + 1 + CONT_W
        if above:
            hit = np.flatnonzero(h[j + 1:e] >= lv + CONT_U * s.u)
        else:
            hit = np.flatnonzero(lo[j + 1:e] <= lv - CONT_U * s.u)
        j5 = idx5[(idx5 > j) & (idx5 < e)]
        back = j5[c[j5] < lv] if above else j5[c[j5] > lv]
        ih = j + 1 + int(hit[0]) if hit.size else None
        ib = int(back[0]) if back.size else None
        if ih is not None and (ib is None or ih <= ib):
            cont = 1.0
        elif ib is not None:
            cont = 0.0
    return touch, pausa, cont, reac


# ----------------------------------------------------------------------------- eventos
def build(a: dict, symbol: str, seed: int = 21) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    t = a["t"].astype(np.int64)
    idx5 = np.flatnonzero((t + MIN) % 300_000 == 0)
    refs = day_refs(a)
    sw1, sw4 = swings(a, 60), swings(a, 240)
    need = SIG_N + 1
    Ts = t[(t % H_MS == 0)]
    snaps: dict[int, Snap] = {}
    for T in Ts.tolist():
        i1 = int(np.searchsorted(t, T))
        if i1 < need or i1 + 260 >= len(t) or t[i1 - need] != T - need * MIN or t[i1 + 260] != T + 260 * MIN:
            continue
        s = Snap(a, i1, T, idx5)
        if s.sig > 0:
            snaps[T] = s
    keys = np.array(sorted(snaps))
    rounds = symbol.startswith("BTC")
    rows = []
    for T in keys.tolist():
        s = snaps[T]
        cand = np.array([T + k * DAY for k in (-7, -6, -5, -4, -3, -2, -1, 1, 2, 3, 4, 5, 6, 7)
                         if T + k * DAY in snaps and ((T + k * DAY >= HOLDOUT) == (T >= HOLDOUT))], dtype=np.int64)
        seen = set()
        for tipo, lv in levels_at(a, s.i1, T, refs, sw1, sw4, s.c0, s.u, rounds):
            d = (lv - s.c0) / s.u
            if not (DMIN <= abs(d) <= DMAX) or (tipo, round(lv, 2)) in seen:
                continue
            seen.add((tipo, round(lv, 2)))
            above = d > 0
            real = metrics(a, s, lv, above, idx5)
            ctrl = (np.nan,) * 4
            if cand.size:
                s2 = snaps[int(cand[rng.integers(cand.size)])]
                l2 = s2.c0 + d * s2.u
                ctrl = metrics(a, s2, l2, above, idx5)
            m1 = metrics(a, s, s.c0 + abs(d) * s.u, True, idx5)
            m2 = metrics(a, s, s.c0 - abs(d) * s.u, False, idx5)
            mir = tuple(x if np.isnan(y) else y if np.isnan(x) else (x + y) / 2 for x, y in zip(m1, m2))
            rows.append((TIPOS.index(tipo), T, d, *real, *ctrl, *mir))
    arr = np.array(rows, float)
    cols = ["tipo", "T", "d"] + [f"{g}_{p}" for g in ("r", "c", "m") for p in PROPS]
    return {k: arr[:, i] for i, k in enumerate(cols)}


# ----------------------------------------------------------------------------- estadística
def effect(ev: dict, m: np.ndarray, prop: str, ctrl: str = "c", n_boot: int = 2000, seed: int = 5) -> dict:
    x, y = ev[f"r_{prop}"][m], ev[f"{ctrl}_{prop}"][m]
    days = (ev["T"][m] // DAY).astype(np.int64)
    if not len(days):
        return {"n": 0}
    ud, inv = np.unique(days, return_inverse=True)
    vx, vy = ~np.isnan(x), ~np.isnan(y)
    sx = np.bincount(inv, np.where(vx, x, 0), len(ud)); nx = np.bincount(inv, vx.astype(float), len(ud))
    sy = np.bincount(inv, np.where(vy, y, 0), len(ud)); ny = np.bincount(inv, vy.astype(float), len(ud))
    if nx.sum() < 2 or ny.sum() < 2:
        return {"n": int(nx.sum())}
    mx, my = sx.sum() / nx.sum(), sy.sum() / ny.sum()
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(ud), (n_boot, len(ud)))
    bx = sx[idx].sum(1) / np.maximum(nx[idx].sum(1), 1)
    by = sy[idx].sum(1) / np.maximum(ny[idx].sum(1), 1)
    diff = bx - by
    ratio = bx / np.where(by == 0, np.nan, by)
    se = float(diff.std())
    z = (mx - my) / se if se > 0 else 0.0
    p = float(math.erfc(abs(z) / math.sqrt(2)))
    return {"n": int(nx.sum()), "n_ctrl": int(ny.sum()), "dias": int(len(ud)), "real": float(mx), "ctrl": float(my),
            "diff": float(mx - my), "ratio": float(mx / my) if my else float("nan"), "p": p,
            "ic95_ratio": [float(np.nanpercentile(ratio, 2.5)), float(np.nanpercentile(ratio, 97.5))],
            "ic95_diff": [float(np.percentile(diff, 2.5)), float(np.percentile(diff, 97.5))]}


def _texto(prop: str, r: dict) -> str:
    q = r["ratio"]
    if prop == "iman":
        return f"se toca {q:.2f}× más que un nivel al azar a la misma distancia (60 min)"
    if prop == "pausa":
        return f"al tocarlo el precio se mueve {1 - q:.0%} menos en 15 min que en un nivel al azar"
    if prop == "continuacion":
        return f"si cierra 5m al otro lado, sigue {q:.2f}× más que tras romper un nivel al azar"
    return f"al tocarlo el precio reacciona {q:.2f}× más fuerte (30 min) que en un nivel al azar"


def analyze(ev: dict, n_boot: int = 2000) -> dict:
    T = ev["T"]
    hold, disc = T >= HOLDOUT, T < HOLDOUT
    yr = np.array([datetime.fromtimestamp(x / 1000, timezone.utc).year for x in T])
    periods = [(str(y), disc & (yr == y)) for y in range(2021, 2026)] + [("2026H1", disc & (yr == 2026))]
    res, valid = {}, {}
    for ti, tipo in enumerate(TIPOS):
        mt = ev["tipo"] == ti
        for prop in PROPS:
            rh = effect(ev, mt & hold, prop, n_boot=n_boot)
            rd = effect(ev, mt & disc, prop, n_boot=n_boot)
            rm = effect(ev, mt & hold, prop, ctrl="m", n_boot=n_boot)
            per = {k: effect(ev, mt & m, prop, n_boot=200).get("diff") for k, m in periods}
            r = {"holdout": rh, "descubrimiento": rd, "espejo_holdout": rm, "por_periodo": per}
            if rh.get("n", 0) and "diff" in rh and "diff" in rd:
                sg = np.sign(rh["diff"])
                c1 = rh["p"] < ALPHA
                c2 = np.sign(rd["diff"]) == sg and rd["p"] < 0.05 and sum(1 for v in per.values() if v is not None and np.sign(v) == sg) >= 4
                c3 = "diff" in rm and np.sign(rm["diff"]) == sg
                c4 = abs(rh["ratio"] - 1) >= MIN_EFFECT
                c5 = rh["n"] >= MIN_N_HOLD
                good = sg == GOOD[prop]
                r["criterios"] = {"p_holdout": bool(c1), "descubrimiento": bool(c2), "espejo": bool(c3), "tamano": bool(c4),
                                  "n": bool(c5), "sentido_importa": bool(good)}
                r["validado"] = bool(c1 and c2 and c3 and c4 and c5 and good)
                if r["validado"] and (tipo not in valid or abs(rh["ratio"] - 1) > abs(valid[tipo]["_r"] - 1)):
                    valid[tipo] = {"propiedad": {"iman": "imán", "continuacion": "continuación", "reaccion": "reacción"}.get(prop, prop),
                                   "texto": _texto(prop, rh), "n": rh["n"],
                                   "ic": [round(x, 3) for x in rh["ic95_ratio"]], "ratio": round(rh["ratio"], 3), "peso": PESO,
                                   "p": rh["p"], "_r": rh["ratio"]}
            res[f"{tipo}:{prop}"] = r
    for v in valid.values():
        v.pop("_r")
    return {"alpha_bonferroni": ALPHA, "resultados": res, "validados": valid}


def run(symbol: str, n_boot: int) -> dict:
    a = load_arrays(symbol)
    ev = build(a, symbol)
    out = analyze(ev, n_boot)
    out["n_eventos"] = {t: int((ev["tipo"] == i).sum()) for i, t in enumerate(TIPOS)}
    out["symbol"] = symbol
    out["holdout_desde"] = "2026-06-01"
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTCUSDT")
    ap.add_argument("--boot", type=int, default=2000)
    ap.add_argument("--out", default=None)
    ap.add_argument("--write", action="store_true", help="escribe btcintel/validated/niveles_v2.json (solo BTC)")
    ns = ap.parse_args(argv)
    r = run(ns.symbol, ns.boot)
    txt = json.dumps(r, indent=1, ensure_ascii=False, default=float)
    if ns.out:
        Path(ns.out).write_text(txt)
    if ns.write:
        L.NK_STATS_PATH.write_text(json.dumps({"fuente": "docs/research/niveles_v2.md", "symbol": ns.symbol,
                                               "fecha": datetime.now(timezone.utc).date().isoformat(),
                                               "holdout_desde": r["holdout_desde"], "alpha": r["alpha_bonferroni"],
                                               "validados": r["validados"]}, indent=1, ensure_ascii=False))
    print(json.dumps({"validados": r["validados"], "n_eventos": r["n_eventos"]}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
