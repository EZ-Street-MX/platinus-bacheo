"""Validación de la probabilidad de primer paso "toca tp antes que el stop" (pre-registro: docs/research/primer_paso.md).

Uso:
  python3 -m btcintel.research.primer_paso_bt dev            # walk-forward 2023-06..2025-11 (NO toca el holdout)
  python3 -m btcintel.research.primer_paso_bt final          # holdout 2025-12..2026-11 (requiere dev) + tabla candidata
Salidas: .cache/primer_paso_{dev,final}.json y .cache/primer_paso_tabla_candidata.json (copiar a btcintel/validated/primer_paso.json
solo si cumple). v2 (2026-12-09): la fuente por celda (a1/g) se elige SOLO con dev; los datos >= 2026-12-01 están sellados (holdout nuevo).
Solo numpy. Todo causal: sigma HAR walk-forward (etapa 1), tablas entrenadas con orígenes anteriores al test menos embargo (etapa 2).
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from .. import rangecast as rc
from .. import volmodel as vm
from ..config import ROOT
from ..primer_paso import p_barrera

HS = {15: 3, 60: 12, 240: 48}                      # horizonte (min) -> bloques de 5m
K_GRID = (0.2, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0)   # v2 (2026-12-09): 0.2-4 sigma_H (v1: 0.5-3 -> 47.6 % None a 60 min)
K_INT = (0.25, 0.4, 1.25, 2.5)                     # solo verificación de interpolación (holdout)
K_ALL = tuple(sorted(K_GRID + K_INT))
DAY = 86_400_000
START_MONTHS = 18
REFIT_DAYS = 90
DEV_START = "2023-06-01"
HOLD_START = "2025-12-01"
HOLD_END = "2026-12-01"
PSEUDO = 200.0
MAX_ERR_CELDA_PP = 2.0                              # criterio por celda (dev Y holdout); = primer_paso.MAX_ERR_PP
NMIN_ERR = 200                                     # bins con n >= NMIN_ERR entran al error máximo
CACHE = ROOT / ".cache"


def ms(d: str) -> int:
    return int(datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() * 1000)


def limpio(X: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Filas válidas para ajustar el HAR: sin bloques de RV = 0 (mantenimiento/plano) que dan log(EPS) = -32 y rompen el
    ajuste y el smearing (hallazgo 2026-12-09: rangecast 15m quedó con smear 20.9 y sigma ~4x)."""
    lo = np.log(1e-12)
    return np.isfinite(y) & (y > 1e-12) & np.isfinite(X).all(1) & (X[:, 1:] > lo).all(1)


def har_final(sym: str) -> dict:
    """Coeficientes HAR por horizonte ajustados con orígenes cuyo futuro cierra antes del holdout (los de la tabla)."""
    from ..ml.corto import load_klines
    a = load_klines(sym)
    blk = rc.blocks({k: a[k] for k in ("t", "h", "l", "c")})
    o = np.arange(max(vm.WINDOWS) - 1, len(blk["c"]) - max(HS.values()) - 1)
    X = vm.har_features(blk["rv"])[o]
    out = {}
    for H, h in HS.items():
        y = vm.fut_mean(blk["rv"], h)[o]
        tr = (blk["t"][o] + vm.BLOCK_MS + h * vm.BLOCK_MS < ms(HOLD_START)) & limpio(X, y)
        out[str(H)] = {**vm.fit_har(X[tr], y[tr]), "h": h}
    return out


# ------------------------------------------------------------------ etapa 1: orígenes, sigma OOS, caminos
def build(sym: str) -> dict:
    cp = CACHE / f"primer_paso_v2_{sym}.npz"           # v2: K_ALL cambió (la caché v1 no sirve)
    if cp.exists():
        z = np.load(cp)
        return {k: z[k] for k in z.files}
    from ..ml.corto import load_klines
    out = build_datos(load_klines(sym))
    CACHE.mkdir(exist_ok=True)
    np.savez(cp, **out)
    return out


def origenes(a: dict, desde_ms: int | None = None) -> tuple[dict, dict]:
    """Orígenes (cierre de bloque 15 m con futuro 4 h contiguo) de las barras 1m `a` (t,h,l,c[,v,bv]). Devuelve (blk, org) con
    org = t (cierre), c0, i1 (última vela 1m del bloque), X (features HAR), o (índice de bloque). `desde_ms`: solo t >= desde_ms."""
    blk = rc.blocks({k: a[k] for k in ("t", "h", "l", "c")})
    nb = len(blk["c"])
    o = np.arange(max(vm.WINDOWS) - 1, nb - max(HS.values()) - 1)
    o = o[(blk["t"][o] + vm.BLOCK_MS) % (3 * vm.BLOCK_MS) == 0]                 # cierre de bloque alineado a 15 min
    o = o[blk["t"][o + 48] - blk["t"][o] == 48 * vm.BLOCK_MS]                   # futuro contiguo
    t_end = blk["t"][o] + vm.BLOCK_MS                                           # instante de decisión (cierre)
    i1 = np.searchsorted(a["t"], t_end - 60_000)                                # última vela 1m del bloque
    ok = (i1 + 240 < len(a["t"])) & (i1 >= 1440)
    ok[ok] &= (a["t"][i1[ok] + 240] - a["t"][i1[ok]] == 240 * 60_000) & (a["t"][i1[ok]] == t_end[ok] - 60_000)
    if desde_ms is not None:
        ok &= t_end >= desde_ms
    o, t_end, i1 = o[ok], t_end[ok], i1[ok]
    return blk, {"t": t_end, "c0": a["c"][i1], "i1": i1, "o": o, "X": vm.har_features(blk["rv"])[o]}


def _toques(a: dict, i1: np.ndarray, c0: np.ndarray, sig: dict) -> tuple[dict, dict]:
    """Primer paso: índice (0..H-1) de la primera vela 1m que toca k·sigma_H (k en K_ALL); H = no toca. sig: {H: sigma por origen}."""
    tu = {H: np.full((len(i1), len(K_ALL)), H, np.int16) for H in sig}
    td = {H: np.full((len(i1), len(K_ALL)), H, np.int16) for H in sig}
    for s0 in range(0, len(i1), 20_000):
        sl = slice(s0, min(s0 + 20_000, len(i1)))
        idx = i1[sl, None] + np.arange(1, 241)[None, :]
        U = np.maximum.accumulate(np.log(a["h"][idx] / c0[sl, None]), axis=1).astype(np.float32)
        D = np.minimum.accumulate(np.log(a["l"][idx] / c0[sl, None]), axis=1).astype(np.float32)
        for H in sig:
            sg = sig[H][sl]
            for j, k in enumerate(K_ALL):
                x = (k * sg)[:, None]
                tu[H][sl, j] = (U[:, :H] < x).sum(1)
                td[H][sl, j] = (D[:, :H] > -x).sum(1)
    return tu, td


def build_datos(a: dict, inicio_dias: int = START_MONTHS * 30) -> dict:
    """Etapa 1 sobre barras 1m `a` (t,h,l,c,v,bv): sigma HAR walk-forward (OOS, refit cada REFIT_DAYS) y primer paso por origen."""
    blk, org = origenes(a)
    o, t_end, i1, X = org["o"], org["t"], org["i1"], org["X"]
    sig = {}
    t0 = t_end[0] + inicio_dias * DAY
    for H, h in HS.items():
        y = vm.fut_mean(blk["rv"], h)[o]
        s = np.full(len(o), np.nan)
        cut = t0
        while cut < t_end[-1]:
            tr = (t_end + h * vm.BLOCK_MS < cut) & limpio(X, y)
            te = (t_end >= cut) & (t_end < cut + REFIT_DAYS * DAY)
            m = vm.fit_har(X[tr], y[tr])
            s[te] = np.sqrt(vm.har_pred(X[te], m) * h)
            cut += REFIT_DAYS * DAY
        sig[H] = s
    c0 = org["c0"]
    out = {"t": t_end, "c0": c0}
    for H in HS:
        out[f"sig{H}"] = sig[H]
    tu, td = _toques(a, i1, c0, sig)
    for H in HS:
        out[f"tu{H}"], out[f"td{H}"] = tu[H], td[H]
    # condicionantes (causales: solo velas <= i1)
    v, bv, c = a["v"], a["bv"], a["c"]
    cv, cb = np.concatenate([[0], np.cumsum(v)]), np.concatenate([[0], np.cumsum(bv)])
    sv, sb = cv[i1 + 1] - cv[i1 - 14], cb[i1 + 1] - cb[i1 - 14]
    out["delta15"] = np.where(sv > 0, (2 * sb - sv) / np.maximum(sv, 1e-12), 0.0)
    out["mom60"] = np.log(c0 / c[i1 - 60])
    out["hora"] = ((t_end // 3_600_000) % 24).astype(np.int8)
    out["i1"] = i1
    return out


_A = None


def _zonas_worker(i: int) -> tuple[float, float]:
    from .. import micro_levels as ml
    a = _A
    s = slice(i - 1439, i + 1)
    a1 = {k: a[k][s].astype(float) for k in ("t", "o", "h", "l", "c", "v")}
    now = int(a["t"][i]) + 60_000
    px = float(a["c"][i])
    zs = ml.compute_tf("1m", a1, now) + ml.compute_tf("5m", a1, now)
    up = [z["desde"] for z in zs if z["tipo"] == "resistencia"]
    dn = [z["hasta"] for z in zs if z["tipo"] == "soporte"]
    du = min((max(np.log(u / px), 0.0) for u in up), default=np.inf)
    dd = min((max(np.log(px / d), 0.0) for d in dn), default=np.inf)
    return du, dd


def zonas(sym: str, i1: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Distancia log a la zona micro más cercana arriba (resistencia) y abajo (soporte); inf si no hay. (n, 2)."""
    cp = CACHE / f"primer_paso_zonas_{sym}.npy"
    if cp.exists():
        return np.load(cp)
    global _A
    from multiprocessing import get_context
    from ..ml.corto import load_klines
    _A = load_klines(sym)
    out = np.full((len(i1), 2), np.nan)
    sel = np.where(t >= ms("2022-05-01"))[0]                        # etapa 2 empieza con OOS de etapa 1 (2022-06)
    with get_context("fork").Pool(4) as pool:
        res = pool.map(_zonas_worker, i1[sel].tolist(), chunksize=500)
    out[sel] = np.array(res)
    np.save(cp, out)
    return out


# ------------------------------------------------------------------ etapa 2: tablas y evaluación
def pairs(ks) -> list[tuple[int, int]]:
    return [(K_ALL.index(a), K_ALL.index(b)) for a in ks for b in ks]


def outcomes(d: dict, H: int, prs) -> tuple[np.ndarray, np.ndarray]:
    """y (n, P, 2) [lado 0=long, 1=short] y ambigüedad (ambos en la misma vela 1m)."""
    tu, td = d[f"tu{H}"].astype(np.int32), d[f"td{H}"].astype(np.int32)
    ia, ib = np.array([p[0] for p in prs]), np.array([p[1] for p in prs])
    L = (tu[:, ia] < td[:, ib]) & (tu[:, ia] < H)
    S = (td[:, ia] < tu[:, ib]) & (td[:, ia] < H)
    amb = np.stack([(tu[:, ia] == td[:, ib]) & (tu[:, ia] < H), (td[:, ia] == tu[:, ib]) & (td[:, ia] < H)], -1)
    return np.stack([L, S], -1), amb


def bins_for(d: dict, name: str, H: int, prs, tr: np.ndarray, zn: np.ndarray | None) -> tuple[np.ndarray, int]:
    """Índice de bin por fila (n, P, 2) para el condicionante; cuantiles del train."""
    n, P = len(d["t"]), len(prs)
    side = np.array([1.0, -1.0])

    def qbin(x2, nq=5):                                # x2 (n,2) alineado al lado
        e = np.quantile(x2[tr][np.isfinite(x2[tr])], np.linspace(0, 1, nq + 1)[1:-1])
        b = np.searchsorted(e, x2)
        return np.broadcast_to(b[:, None, :], (n, P, 2)), nq
    if name == "b_vol":
        x = np.log(d["sig15"])
        return qbin(np.stack([x, x], 1))
    if name == "d_delta":
        return qbin(d["delta15"][:, None] * side)
    if name == "f_mom":
        return qbin((d["mom60"] / d["sig60"])[:, None] * side)
    if name == "g_vol_hora":                          # corrección por régimen: tercil de sigma_H × bloque de 4 h UTC
        x = np.log(d[f"sig{H}"])
        e = np.quantile(x[tr], [1 / 3, 2 / 3])
        b = np.searchsorted(e, x) * 6 + (d["hora"] // 4).astype(int)
        return np.broadcast_to(b[:, None, None], (n, P, 2)), 18
    if name == "e_hora":
        b = (d["hora"] // 4).astype(int)
        return np.broadcast_to(b[:, None, None], (n, P, 2)), 6
    if name == "c_zonas":
        sg = d[f"sig{H}"]
        ka = np.array([K_ALL[p[0]] for p in prs]); kb = np.array([K_ALL[p[1]] for p in prs])
        up, dn = zn[:, 0][:, None], zn[:, 1][:, None]
        dtp = ka[None, :] * sg[:, None]; dst = kb[None, :] * sg[:, None]
        obst_l, prot_l = up < dtp, dn < dst                      # long: resistencia antes del tp / soporte antes del stop
        obst_s, prot_s = dn < dtp, up < dst
        b = np.stack([obst_l * 2 + prot_l, obst_s * 2 + prot_s], -1).astype(int)
        return b, 4
    raise ValueError(name)


def fit_table(y: np.ndarray, tr: np.ndarray, b: np.ndarray | None = None, nb: int = 1, null: np.ndarray | None = None):
    """Frecuencias por (par[, bin]) agrupando lados. Sin bins => nulo a1 (P,). Con bins => (P, nb) contraído al nulo."""
    yt = y[tr]
    P = y.shape[1]
    if b is None:
        return yt.mean((0, 2)), np.full(P, yt.shape[0] * 2)
    bt = b[tr]
    key = (np.arange(P)[None, :, None] * nb + bt).ravel()
    S = np.bincount(key, weights=yt.ravel(), minlength=P * nb).reshape(P, nb)
    N = np.bincount(key, minlength=P * nb).reshape(P, nb)
    return (S + PSEUDO * null[:, None]) / (N + PSEUDO), N


def reliability(p: np.ndarray, y: np.ndarray, nmin: int = NMIN_ERR, grupos: np.ndarray | None = None, B: int = 400,
                seed: int = 0) -> dict:
    """Fiabilidad por bins fijos de 0.1: TODOS los bins con n > 0, con IC95 de (freq - p_media) en pp. `max_err_pp` = máx |p_media - freq|
    sobre los bins con n >= nmin (99.0 si ninguno llega); `max_err_todos_pp` incluye todos. IC: bootstrap de bloques por `grupos` (p.ej.
    semana; los orígenes se solapan y los pares de un mismo origen están correlacionados) o, sin grupos, binomial iid (optimista)."""
    p, y = np.asarray(p, float).ravel(), np.asarray(y, float).ravel()
    g = None if grupos is None else np.asarray(grupos).ravel()
    b = np.clip((p * 10).astype(int), 0, 9)
    rng = np.random.default_rng(seed)
    rows, mx, mxa, nq = [], 0.0, 0.0, 0
    for i in range(10):
        m = b == i
        n = int(m.sum())
        if n == 0:
            continue
        pm, fr = float(p[m].mean()), float(y[m].mean())
        if g is not None:
            _, inv = np.unique(g[m], return_inverse=True)
            sy, sp, nn = (np.bincount(inv, weights=y[m]), np.bincount(inv, weights=p[m]), np.bincount(inv).astype(float))
            idx = rng.integers(0, len(nn), (B, len(nn)))
            d = (sy[idx].sum(1) - sp[idx].sum(1)) / nn[idx].sum(1)
            ic = [round(100 * float(np.quantile(d, 0.025)), 2), round(100 * float(np.quantile(d, 0.975)), 2)]
        else:
            se = np.sqrt(max(fr * (1 - fr), 1e-12) / n)
            ic = [round(100 * (fr - pm - 1.96 * se), 2), round(100 * (fr - pm + 1.96 * se), 2)]
        rows.append({"bin": f"{i/10:.1f}-{(i+1)/10:.1f}", "p_media": round(pm, 4), "freq": round(fr, 4), "n": n, "ic95_pp": ic})
        mxa = max(mxa, abs(pm - fr))
        if n >= nmin:
            mx, nq = max(mx, abs(pm - fr)), nq + 1
    return {"bins": rows, "max_err_pp": round(100 * mx, 2) if nq else 99.0, "max_err_todos_pp": round(100 * mxa, 2), "nmin_err": nmin}


def boot_p(diff_week: np.ndarray, n_week: np.ndarray, B: int = 2000, seed: int = 0) -> tuple[float, float, float]:
    """Media de (Brier_cond - Brier_nulo); IC95 y p unilateral (H1: < 0) por bootstrap de bloques de 7 días."""
    rng = np.random.default_rng(seed)
    k = len(diff_week)
    idx = rng.integers(0, k, (B, k))
    bs = diff_week[idx].sum(1) / n_week[idx].sum(1)
    m = diff_week.sum() / n_week.sum()
    return float(m), float(np.mean(bs >= 0)), [float(np.quantile(bs, 0.025)), float(np.quantile(bs, 0.975))]


CONDS = ("b_vol", "c_zonas", "d_delta", "e_hora", "f_mom", "g_vol_hora")


def evaluate(d: dict, zn: np.ndarray, folds: list[tuple[int, int]], prs, conds=CONDS) -> dict:
    """Walk-forward por folds [ini, fin): predicciones OOS de a0, a1 y cada condicionante; Brier y fiabilidad."""
    t = d["t"]
    week = (t // (7 * DAY)).astype(np.int64)
    a0 = np.array([p_barrera(K_ALL[a], K_ALL[b]) for a, b in prs])
    res = {"por_H": {}}
    acc = {k: [] for k in ("y", "a0", "a1", "w", "amb") + tuple(conds)}
    for H in HS:
        y, amb = outcomes(d, H, prs)
        valid = np.isfinite(d[f"sig{H}"])
        preds = {k: np.full(y.shape, np.nan, np.float32) for k in ("a1",) + tuple(conds)}
        te_all = np.zeros(len(t), bool)
        cell = np.full(len(t), -1)                     # celda g (tercil sigma con cortes del TRAIN × bloque 4 h), como en el módulo
        for ini, fin in folds:
            tr = valid & (t + DAY + H * 60_000 < ini)
            te = valid & (t >= ini) & (t < fin)
            if not te.any():
                continue
            te_all |= te
            null, _ = fit_table(y, tr)
            preds["a1"][te] = null[None, :, None]
            for c in conds:
                trc = tr & (np.isfinite(zn[:, 0]) if c == "c_zonas" else True)
                b, nb = bins_for(d, c, H, prs, trc, zn)
                tab, _ = fit_table(y, trc, b, nb, null)
                preds[c][te] = tab[np.arange(len(prs))[None, :, None], b[te]]
                if c == "g_vol_hora":
                    cell[te] = b[te, 0, 0]
        yy = y[te_all].astype(float)
        P0 = np.broadcast_to(a0[None, :, None], yy.shape)
        r = {"n_origenes": int(te_all.sum()), "tasa_ambigua": round(float(amb[te_all].mean()), 4),
             "brier_a0": float(((P0 - yy) ** 2).mean()), "brier_a1": float(((preds["a1"][te_all] - yy) ** 2).mean()),
             "fiab_a0": reliability(P0.ravel(), yy.ravel())}
        wk = np.broadcast_to(week[te_all][:, None, None], yy.shape)
        r["fiab_a1"] = reliability(preds["a1"][te_all], yy, grupos=wk)
        ce = cell[te_all]
        ter = np.where(ce >= 0, ce // 6, np.searchsorted(np.quantile(np.log(d[f"sig{H}"][te_all]), [1 / 3, 2 / 3]),
                                                          np.log(d[f"sig{H}"][te_all])))
        hb = (d["hora"][te_all] // 4).astype(int)
        r["celdas"] = {}                               # 18 celdas tercil×4h: error a1 y g (bins n >= NMIN_ERR) e IC por semanas
        if "g_vol_hora" in conds:
            for ci in range(18):
                mm = ce == ci
                if not mm.any():
                    continue
                ra = reliability(preds["a1"][te_all][mm], yy[mm], grupos=wk[mm])
                rg = reliability(preds["g_vol_hora"][te_all][mm], yy[mm], grupos=wk[mm])
                r["celdas"][str(ci)] = {"n_origenes": int(mm.sum()), "a1": ra["max_err_pp"], "g": rg["max_err_pp"],
                                        "brier_a1": float(((preds["a1"][te_all][mm] - yy[mm]) ** 2).mean()),
                                        "brier_g": float(((preds["g_vol_hora"][te_all][mm] - yy[mm]) ** 2).mean()),
                                        "fiab_a1": ra["bins"], "fiab_g": rg["bins"]}
        r["estratos"] = {}
        for nm, g, ng in (("tercil_sigma", ter, 3), ("hora4h", hb, 6)):
            for gi in range(ng):
                mm = g == gi
                r["estratos"][f"{nm}_{gi}"] = {k: reliability(np.broadcast_to(v[te_all][mm] if k != "a0" else P0[mm], yy[mm].shape).ravel(),
                                                              yy[mm].ravel())["max_err_pp"]
                                               for k, v in (("a0", None), ("a1", preds["a1"]), ("g_vol_hora", preds.get("g_vol_hora")))
                                               if k == "a0" or v is not None}
        res["por_H"][H] = r
        acc["y"].append(yy); acc["a0"].append(P0); acc["a1"].append(preds["a1"][te_all])
        acc["w"].append(np.broadcast_to(week[te_all][:, None, None], yy.shape))
        acc["zmask"] = acc.get("zmask", []) + [np.broadcast_to(np.isfinite(zn[te_all, 0])[:, None, None], yy.shape)]
        for c in conds:
            acc[c].append(preds[c][te_all])
    Y = np.concatenate([x.ravel() for x in acc["y"]])
    W = np.concatenate([x.ravel() for x in acc["w"]])
    ZM = np.concatenate([x.ravel() for x in acc["zmask"]])
    A1 = np.concatenate([x.ravel() for x in acc["a1"]])
    A0 = np.concatenate([x.ravel() for x in acc["a0"]])
    res["brier_a0"], res["brier_a1"] = float(((A0 - Y) ** 2).mean()), float(((A1 - Y) ** 2).mean())
    res["fiab_a1"] = reliability(A1, Y)
    res["condicionantes"] = {}
    for c in conds:
        Pc = np.concatenate([x.ravel() for x in acc[c]])
        m = ZM if c == "c_zonas" else np.ones(len(Y), bool)
        dif = (Pc[m] - Y[m]) ** 2 - (A1[m] - Y[m]) ** 2
        wk, inv = np.unique(W[m], return_inverse=True)
        dw = np.bincount(inv, weights=dif); nw = np.bincount(inv).astype(float)
        mean, p, ci = boot_p(dw, nw)
        b1 = float(((A1[m] - Y[m]) ** 2).mean())
        res["condicionantes"][c] = {"brier": float(((Pc[m] - Y[m]) ** 2).mean()), "brier_a1_misma_muestra": b1,
                                    "dif": mean, "mejora_rel_pct": round(-100 * mean / b1, 3), "ic95": ci, "p": p,
                                    "fiab": reliability(Pc[m], Y[m])["max_err_pp"]}
    return res


def folds_dev() -> list[tuple[int, int]]:
    out, s = [], ms(DEV_START)
    while s < ms(HOLD_START):
        out.append((s, min(s + REFIT_DAYS * DAY, ms(HOLD_START))))
        s += REFIT_DAYS * DAY
    return out


def _H(dct: dict, H: int):
    return dct[str(H)] if str(H) in dct else dct[H]


def elegir_celdas(dev_H: dict, hold_H: dict, max_pp: float = MAX_ERR_CELDA_PP) -> list[dict]:
    """Regla v2 (pre-registrada 2026-12-09, tras la auditoría de fuga): la FUENTE de cada celda tercil×4h se elige SOLO con dev
    (walk-forward): g si su error dev < max_pp y su Brier dev <= el de a1; si no, a1 si su error dev < max_pp; si no, None. El holdout
    solo CONFIRMA (error < max_pp, si no None); nunca elige. Para g el holdout 2025-12..2026-11 NO es independiente (la v1 lo usó para
    activar g: `g_ok`), por eso se marca `holdout_independiente=False`."""
    out = []
    for ci in range(18):
        dv, ho = (dev_H.get("celdas") or {}).get(str(ci)), (hold_H.get("celdas") or {}).get(str(ci))
        if not dv or not ho:
            out.append({"fuente": None, "motivo": "sin datos"})
            continue
        f = None
        if dv["g"] < max_pp and dv["brier_g"] <= dv["brier_a1"]:
            f = "g"
        elif dv["a1"] < max_pp:
            f = "a1"
        ent = {"fuente_dev": f, "err_dev_pp": dv[f] if f else min(dv["a1"], dv["g"]), "n_dev": dv["n_origenes"],
               "err_marginal_dev_pp": dv["a1"], "err_marginal_holdout_pp": ho["a1"],   # respaldo honesto: error de la marginal EN esta celda
               "err_holdout_pp": ho[f] if f else None, "n_holdout": ho["n_origenes"], "holdout_independiente": f != "g"}
        if f is None:
            ent.update(fuente=None, motivo=f"dev: a1 {dv['a1']} pp, g {dv['g']} pp >= {max_pp}")
        elif ho[f] >= max_pp:
            ent.update(fuente=None, motivo=f"holdout {f} {ho[f]} pp >= {max_pp}")
        else:
            ent["fuente"] = f
        out.append(ent)
    return out


def table_json(datos: dict, final: dict, dev: dict) -> dict:
    """Tabla v2: a1 y g entrenadas con todo lo anterior al holdout; fuente por celda elegida con dev (`elegir_celdas`)."""
    prs = pairs(K_GRID)
    nk = len(K_GRID)
    out = {"version": 2, "fit_version": FIT_VERSION, "fecha": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "k_grid": list(K_GRID),
           "horizontes_min": list(HS), "entrenado_hasta": HOLD_START, "holdout": [HOLD_START, HOLD_END],
           "holdout_nuevo_sellado_desde": HOLD_END, "max_err_celda_pp": MAX_ERR_CELDA_PP, "nmin_err": NMIN_ERR,
           "regla_empate": "ambos tocados en la misma vela 1m = gana el stop (conservador)",
           "sigma": "HAR de `har` (= har_final, ajuste < holdout, sin RV=0) sqrt(F*h) del mismo horizonte (log-precio); "
                    "la tabla se calibró con el sigma walk-forward (ratio en vivo/tabla 1.001, p5-p95 0.995-1.008)", "simbolos": {}}
    for sym, d in datos.items():
        t = d["t"]
        sd = {}
        for H in HS:
            y, _ = outcomes(d, H, prs)
            tr = np.isfinite(d[f"sig{H}"]) & (t + DAY + H * 60_000 < ms(HOLD_START))
            null, N = fit_table(y, tr)
            hr, dr = _H(final[sym]["holdout"]["por_H"], H), _H(dev[sym]["por_H"], H)
            b, nb = bins_for(d, "g_vol_hora", H, prs, tr, None)
            gt, gN = fit_table(y, tr, b, nb, null)
            cuts = np.quantile(np.log(d[f"sig{H}"][tr]), [1 / 3, 2 / 3])
            cel = elegir_celdas(dr, hr)
            sd[str(H)] = {"p": np.round(null.reshape(nk, nk), 5).tolist(),
                          "g": {"usar": any(c.get("fuente") == "g" for c in cel), "log_sigma_cortes": cuts.tolist(),
                                "bins": "tercil_sigma*6 + hora_utc//4", "p": np.round(gt.T.reshape(nb, nk, nk), 5).tolist(),
                                "n_min_celda": int(gN.min()),
                                "err_estratos_holdout_pp": {k: v["g_vol_hora"] for k, v in hr["estratos"].items()}},
                          "celdas": cel,
                          "err_estratos_holdout_pp": {k: v["a1"] for k, v in hr["estratos"].items()},
                          "n_origenes": int(tr.sum()), "fiab_holdout": hr["fiab_a1"], "fiab_dev": dr["fiab_a1"],
                          "brier_holdout": round(hr["brier_a1"], 5), "brier_teorico_holdout": round(hr["brier_a0"], 5)}
        out["simbolos"][sym] = {"H": sd, "har": har_final(sym), "interpolacion_holdout": final[sym].get("interp")}
    return out


# ------------------------------------------------------------------ recalibración semanal (autotrain.py)
FIT_VERSION = 3                                    # v2: rejilla 0.2-4, celdas elegidas en dev; marca de ajuste de la tabla (modelos.FIT_VERSION["primer_paso"])
MIN_ORIGENES = 2000                                # mínimo de orígenes de entrenamiento por horizonte


def tabla_candidata(a: dict, corte_ms: int, inicio_dias: int = START_MONTHS * 30) -> dict | None:
    """Tabla a1 por horizonte + HAR (sin filas RV=0, `limpio`) entrenados SOLO con orígenes cuyo resultado cierra antes de `corte_ms`
    (barras `a` ya recortadas a < corte). Misma construcción que `table_json`. Sin fiabilidad: la rellena `calibrar_holdout`. None si faltan datos."""
    prs = pairs(K_GRID)
    d = build_datos(a, inicio_dias)
    blk, org = origenes(a)
    t, X = d["t"], org["X"]
    out = {"H": {}, "har": {}}
    for H, h in HS.items():
        y_h = vm.fut_mean(blk["rv"], h)[org["o"]]
        tr_h = (t + h * vm.BLOCK_MS < corte_ms) & limpio(X, y_h)
        if tr_h.sum() < MIN_ORIGENES:
            continue
        y, _ = outcomes(d, H, prs)
        tr = np.isfinite(d[f"sig{H}"]) & (t + DAY + H * 60_000 < corte_ms)
        if tr.sum() < MIN_ORIGENES:
            continue
        null, _ = fit_table(y, tr)
        cuts = np.quantile(np.log(d[f"sig{H}"][tr]), [1 / 3, 2 / 3])
        out["har"][str(H)] = {**vm.fit_har(X[tr_h], y_h[tr_h]), "h": h}
        out["H"][str(H)] = {"p": np.round(null.reshape(len(K_GRID), len(K_GRID)), 5).tolist(),
                            "g": {"usar": False, "log_sigma_cortes": cuts.tolist(), "bins": "tercil_sigma*6 + hora_utc//4"},
                            "n_origenes": int(tr.sum())}
    return out if out["H"] else None


def muestras_tabla(a: dict, org: dict, tab_sym: dict, H: int) -> dict | None:
    """Evalúa una tabla (con SU HAR, tal como se despliega) sobre los orígenes `org` (de `origenes`): brier por origen (media de pares×lados),
    resultados y = tp antes que stop (empate = stop). None si la tabla no cubre H o no hay orígenes válidos."""
    prs = pairs(K_GRID)
    m, ent = (tab_sym.get("har") or {}).get(str(H)), (tab_sym.get("H") or {}).get(str(H))
    if not m or not ent:
        return None
    X = org["X"]
    ok = np.isfinite(X).all(1) & (X[:, 1:] > np.log(1e-12)).all(1)
    if not ok.any():
        return None
    sg = np.sqrt(vm.har_pred(X[ok], m) * m["h"])
    tu, td = _toques(a, org["i1"][ok], org["c0"][ok], {H: sg})
    y, _ = outcomes({f"tu{H}": tu[H], f"td{H}": td[H]}, H, prs)
    p = np.asarray(ent["p"], float).reshape(-1)
    bo = ((p[None, :, None] - y) ** 2).mean((1, 2))
    return {"t": org["t"][ok], "sig": sg, "y": y, "p": p, "bo": bo}


def metricas_muestras(ms: dict, mask: np.ndarray | None = None) -> dict:
    mk = np.ones(len(ms["t"]), bool) if mask is None else mask
    y = ms["y"][mk]
    p = np.broadcast_to(ms["p"][None, :, None], y.shape)
    fi = reliability(p, y)
    return {"brier": float(ms["bo"][mk].mean()), "err_pp": fi["max_err_pp"] if fi["bins"] else 99.0, "n": int(mk.sum()),
            "n_dias": int(len(np.unique(ms["t"][mk] // DAY)))}


def calibrar_holdout(ent: dict, ms: dict) -> None:
    """Rellena en la entrada de horizonte la fiabilidad medida en el holdout `ms` (muestras_tabla): fiab_holdout, estratos (tercil sigma y
    hora 4 h UTC; 99 = sin datos suficientes => prob=None) y Brier vs fórmula teórica. Es holdout de ~4 semanas del autotrain, no el de 12 meses."""
    y = ms["y"]
    p = np.broadcast_to(ms["p"][None, :, None], y.shape)
    ent["fiab_holdout"] = reliability(p, y)
    if not ent["fiab_holdout"]["bins"]:
        ent["fiab_holdout"]["max_err_pp"] = 99.0
    cuts = np.asarray(ent["g"]["log_sigma_cortes"], float)
    ter = np.searchsorted(cuts, np.log(ms["sig"]))
    hb = ((ms["t"] // 3_600_000) % 24 // 4).astype(int)
    est = {}
    for nombre, idx in ([(f"tercil_sigma_{i}", ter == i) for i in range(3)] + [(f"hora4h_{i}", hb == i) for i in range(6)]):
        r = reliability(p[idx], y[idx], nmin=500) if idx.any() else {"bins": [], "max_err_pp": 99.0}
        est[nombre] = r["max_err_pp"] if r["bins"] else 99.0
    ent["err_estratos_holdout_pp"] = est
    ce = ter * 6 + hb                                  # error de la marginal en cada celda tercil×4h (bins n >= NMIN_ERR; 99 = sin datos); solo holdout
    ent["err_marginal_celdas_holdout_pp"] = [(lambda m: reliability(p[m], y[m])["max_err_pp"] if m.any() else 99.0)(ce == c) for c in range(18)]
    teo = np.array([[p_barrera(a_, b_) for b_ in K_GRID] for a_ in K_GRID]).reshape(-1)
    ent["brier_holdout"] = round(float(ms["bo"].mean()), 5)
    ent["brier_teorico_holdout"] = round(float(((teo[None, :, None] - y) ** 2).mean()), 5)


def interp_check(d: dict) -> dict:
    """Holdout: pares fuera de la rejilla (k en K_INT) predichos interpolando la tabla vs frecuencia real."""
    from ..primer_paso import _interp_tabla
    t = d["t"]
    gp = pairs(K_GRID)
    ip = [(a, b) for a, b in pairs(K_ALL) if K_ALL[a] in K_INT or K_ALL[b] in K_INT]
    out = {}
    for H in HS:
        y, _ = outcomes(d, H, gp)
        tr = np.isfinite(d[f"sig{H}"]) & (t + DAY + H * 60_000 < ms(HOLD_START))
        te = np.isfinite(d[f"sig{H}"]) & (t >= ms(HOLD_START)) & (t < ms(HOLD_END))
        null, _ = fit_table(y, tr)
        tab = null.reshape(len(K_GRID), len(K_GRID))
        yi, _ = outcomes(d, H, ip)
        p = np.array([_interp_tabla(tab, K_GRID, K_ALL[a], K_ALL[b]) for a, b in ip])
        fr = yi[te].mean((0, 2))
        P = np.broadcast_to(p[None, :, None], yi[te].shape)
        out[str(H)] = {"max_err_par_pp": round(100 * float(np.abs(p - fr).max()), 2),
                       "fiab": reliability(P.ravel(), yi[te].astype(float).ravel())}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="btcintel.research.primer_paso_bt")
    ap.add_argument("modo", choices=["dev", "final"])
    ap.add_argument("--symbols", nargs="*", default=["BTCUSDT", "ETHUSDT"])
    a = ap.parse_args(argv)
    t0 = time.time()
    datos, zns, res = {}, {}, {}
    for sym in a.symbols:
        datos[sym] = build(sym)
        zns[sym] = zonas(sym, datos[sym]["i1"], datos[sym]["t"])
        print(f"{sym}: {len(datos[sym]['t'])} orígenes ({time.time()-t0:.0f}s)", flush=True)
    prs = pairs(K_GRID)
    for sym in a.symbols:
        d = datos[sym]
        if a.modo == "dev":
            res[sym] = evaluate(d, zns[sym], folds_dev(), prs)
        else:
            res[sym] = {"holdout": evaluate(d, zns[sym], [(ms(HOLD_START), ms(HOLD_END))], prs), "interp": interp_check(d)}
        print(f"{sym} listo ({time.time()-t0:.0f}s)", flush=True)
    out = CACHE / f"primer_paso_{a.modo}.json"
    out.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res, default=str)[:200], "\n->", out)
    if a.modo == "final":
        dev = json.loads((CACHE / "primer_paso_dev.json").read_text())       # la elección de celdas usa SOLO dev
        tab = table_json(datos, res, dev)
        ok = all(v["fiab_holdout"]["max_err_pp"] < MAX_ERR_CELDA_PP and v["fiab_dev"]["max_err_pp"] < MAX_ERR_CELDA_PP
                 for s in tab["simbolos"].values() for v in s["H"].values())
        tab["criterio_marginal_ok"] = ok                                # sin hora: tabla marginal < 2 pp en dev y holdout en todo (sym, H)
        # criterio por celda: lo que el módulo emite cumple < 2 pp en dev Y holdout por construcción (celdas/marginales que no -> None)
        tab["criterio_calibracion_ok"] = all(c.get("fuente") is None or max(c["err_dev_pp"], c["err_holdout_pp"]) < MAX_ERR_CELDA_PP
                                             for s in tab["simbolos"].values() for v in s["H"].values() for c in v["celdas"])
        p = CACHE / "primer_paso_tabla_candidata.json"                 # se copia a validated/ a mano solo si cumple (ver docs)
        p.write_text(json.dumps(tab, indent=1))
        print("tabla ->", p, f"criterio marginal <{MAX_ERR_CELDA_PP}pp dev y holdout:", ok)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
