"""Propiedades medibles de la línea de tendencia de `btcintel.trendlines` (pre-registro y resultados: docs/research/trendlines.md).

python3 -m btcintel.research.trendlines_bt estab   # corre el tracker sobre toda la historia (caché) y mide cambios/hora (no mira resultados)
python3 -m btcintel.research.trendlines_bt dev     # (a)(b)(c)(d) en desarrollo 2021-01..2026-05, por periodo, vs control
python3 -m btcintel.research.trendlines_bt final   # holdout 2026-06..2026-11, una sola vez, solo pruebas que pasaron dev
Todo causal: la línea del cierre 5m T usa velas 5m cerradas <= T y sigma15 del bloque recién cerrado; el resultado se mide con
velas 1m posteriores a T con la recta FIJA conocida en T. Solo numpy/stdlib.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from .. import trendlines as tl
from ..primer_paso import cargar as cargar_tabla
from .eventos_bt import cargar, sigma15_min

ROOT = Path(__file__).resolve().parents[2]
MIN, M5, DAY = 60_000, 300_000, 86_400_000
UTC = timezone.utc
HOLD = int(datetime(2026, 6, 1, tzinfo=UTC).timestamp() * 1000)
FIN = int(datetime(2026, 12, 1, tzinfo=UTC).timestamp() * 1000)
INI = int(datetime(2021, 1, 1, tzinfo=UTC).timestamp() * 1000)
PERIODOS = [(f"{y}", int(datetime(y, 1, 1, tzinfo=UTC).timestamp() * 1000), int(datetime(y + 1, 1, 1, tzinfo=UTC).timestamp() * 1000))
            for y in range(2021, 2026)] + [("2026H1", int(datetime(2026, 1, 1, tzinfo=UTC).timestamp() * 1000), HOLD)]
K = 1.0          # alejarse / rebotar / continuar k·sigma15
H = 60           # horizonte (min, velas 1m)
TOL_TOQUE = 0.1  # toque de la recta: extremo a <= 0.1·sigma15
DMIN, DMAX = 0.25, 2.0
ALFA = 0.05 / 3  # Bonferroni m = 3 (a, b, c)
MIN_EF = 0.03    # efecto mínimo práctico 3 pp
CACHE = ROOT / ".cache"


# ---------------- tracker sobre la historia ----------------
def correr_tracker(sym: str = "BTCUSDT") -> dict:
    f = CACHE / f"trendlines_{sym}.npz"
    if f.exists():
        z = np.load(f)
        return {k: z[k] for k in z.files}
    k = cargar(sym)
    t0 = int(k["t"][0])
    off = (-(t0 // MIN) % 5)                       # primer minuto alineado a 5m
    n5 = (len(k["c"]) - off) // 5
    sl = slice(off, off + 5 * n5)
    t5 = k["t"][sl][::5]
    h5 = k["h"][sl].reshape(n5, 5).max(1)
    l5 = k["l"][sl].reshape(n5, 5).min(1)
    c5 = k["c"][sl].reshape(n5, 5)[:, -1]
    sig_min = sigma15_min(k, cargar_tabla(), sym)
    i_next = off + 5 * np.arange(1, n5 + 1)        # minuto que abre tras cerrar el bloque
    sig5 = np.where(i_next < len(sig_min), sig_min[np.minimum(i_next, len(sig_min) - 1)], np.nan)
    tr = tl.TrendTracker()
    W = tr.p.ventana + 2 * tr.p.k
    cols = {c: np.full(n5, np.nan) for c in ("s", "x1", "y1", "slope", "roto", "id", "toques", "off")}
    for i in range(W, n5):
        s = sig5[i]
        a = i + 1 - W
        tr.update(t5[a:i + 1], h5[a:i + 1], l5[a:i + 1], c5[a:i + 1], float(s) if s == s else None)
        L = tr.cur
        if L is not None:
            for c_, v in (("s", L["s"]), ("x1", L["x1"]), ("y1", L["y1"]), ("slope", L["slope"]), ("roto", float(L["roto"])),
                          ("id", L["id"]), ("toques", L["toques"]), ("off", L.get("off", 0.0))):
                cols[c_][i] = v
    out = {"t5": t5, "c5": c5, "sig5": sig5, "cambios": np.array(tr.cambios, np.int64), **cols}
    np.savez(f, **out)
    return out


def estab(sym: str = "BTCUSDT") -> dict:
    z = correr_tracker(sym)
    t5, ids = z["t5"], z["id"]
    con = np.isfinite(ids)
    res = {"cobertura_pct": round(100 * con.mean(), 1)}
    for nom, a, b in PERIODOS + [("holdout", HOLD, FIN), ("todo", INI, FIN)]:
        m = (t5 >= a) & (t5 < b)
        horas = m.sum() / 12
        ch = ((z["cambios"] >= a) & (z["cambios"] < b)).sum()
        # cambios por hora en la peor hora y percentil 99 de cambios en ventanas de 1 h
        cc = z["cambios"][(z["cambios"] >= a) & (z["cambios"] < b)]
        porh = np.bincount(((cc - a) // 3_600_000).astype(int), minlength=int(horas) + 1) if len(cc) else np.zeros(1, int)
        res[nom] = {"cambios_h": round(ch / max(horas, 1), 3), "horas_con_2mas_pct": round(100 * (porh >= 2).mean(), 2),
                    "cobertura_pct": round(100 * con[m].mean(), 1)}
    return res


# ---------------- vida de líneas (d) ----------------
def duraciones(z: dict, a: int, b: int) -> np.ndarray:
    ids, t5 = z["id"], z["t5"]
    ok = np.isfinite(ids) & (t5 >= a) & (t5 < b)
    if not ok.any():
        return np.zeros(0)
    u, first, cnt = np.unique(ids[ok], return_index=True, return_counts=True)
    return cnt / 12.0          # horas visibles (velas 5m con esa línea activa / 12)


# ---------------- eventos ----------------
def _linea_min(x1, y1, slope, m_idx, tmin):
    """Valor log de la recta en los minutos m_idx (t de apertura del minuto)."""
    return y1 + slope * (tmin[m_idx] / M5 - x1)


def _primero(mask: np.ndarray) -> int:
    j = np.flatnonzero(mask)
    return int(j[0]) if len(j) else 10 ** 9


def evento_toque(Lh, Ll, tm, m0, s, x1, y1, slope, lp0, sig):
    """(a) desde m0: ¿toca la recta antes de que el precio se aleje K·sigma más? -> (exito, resuelto, minuto_toque)."""
    m = np.arange(m0, m0 + H)
    v = _linea_min(x1, y1, slope, m, tm)
    if s > 0:
        tq = _primero(Ll[m] - v <= TOL_TOQUE * sig)
        al = _primero(Lh[m] - lp0 >= K * sig)
    else:
        tq = _primero(v - Lh[m] <= TOL_TOQUE * sig)
        al = _primero(lp0 - Ll[m] >= K * sig)
    if tq == al == 10 ** 9:
        return 0, 0, -1
    return int(tq < al), 1, (m0 + tq if tq < 10 ** 9 else -1)


def evento_reaccion(Lh, Ll, Lc, tm, mt, s, x1, y1, slope, sig):
    """(b) tras tocar en mt: ¿se aleja K·sigma (rebote) antes de cruzar K·sigma? + retorno firmado 15 min (sigma)."""
    vt = float(_linea_min(x1, y1, slope, np.array([mt]), tm)[0])
    m = np.arange(mt + 1, mt + 1 + H)
    v = _linea_min(x1, y1, slope, m, tm)
    if s > 0:
        rb = _primero(Lh[m] - vt >= K * sig)
        cr = _primero(v - Ll[m] >= K * sig)
    else:
        rb = _primero(vt - Ll[m] >= K * sig)
        cr = _primero(Lh[m] - v >= K * sig)
    r15 = s * (Lc[mt + 15] - vt) / sig
    if rb == cr == 10 ** 9:
        return 0, 0, r15
    return int(rb < cr), 1, r15


def evento_ruptura(Lh, Ll, tm, m0, s, x1, y1, slope, lp0, sig):
    """(c) tras cierre 5m del lado roto: ¿avanza K·sigma más en la dirección de ruptura antes de volver a la recta?"""
    m = np.arange(m0, m0 + H)
    v = _linea_min(x1, y1, slope, m, tm)
    if s > 0:                       # soporte roto hacia abajo
        go = _primero(lp0 - Ll[m] >= K * sig)
        bk = _primero(Lh[m] >= v)
    else:
        go = _primero(Lh[m] - lp0 >= K * sig)
        bk = _primero(Ll[m] <= v)
    if go == bk == 10 ** 9:
        return 0, 0
    return int(go < bk), 1


def eventos(sym: str, a: int, b: int, seed: int = 5) -> dict:
    """Eventos reales y control pareado (misma geometría en sigma, desplazada 1-7 días; (c) además con movimiento 5m similar)."""
    z = correr_tracker(sym)
    k = cargar(sym)
    tm = k["t"]
    t0 = int(tm[0])
    Lh, Ll, Lc = np.log(k["h"]), np.log(k["l"]), np.log(k["c"])
    t5, c5, sig5 = z["t5"], z["c5"], z["sig5"]
    lc5 = np.log(c5)
    r5 = np.full(len(c5), np.nan)
    r5[1:] = np.diff(lc5) / sig5[1:]
    rng = np.random.default_rng(seed)
    n5 = len(t5)
    nmin = len(tm)
    m_after = lambda i: int((t5[i] + M5 - t0) // MIN)        # noqa: E731  primer minuto tras cerrar el bloque i
    en = lambda i: a <= t5[i] < b and m_after(i) + 2 * H + 20 < nmin and t5[i] + M5 + 2 * H * MIN <= b  # noqa: E731
    valido = np.isfinite(z["id"]) & (z["roto"] == 0) & np.isfinite(sig5)

    def ctrl_idx(i, cond=None):
        for _ in range(40):
            dh = int(rng.integers(24, 169)) * (1 if rng.random() < 0.5 else -1)
            j = i + dh * 12
            if 0 < j < n5 and en(j) and np.isfinite(sig5[j]) and (cond is None or cond(j)):
                return j
        return None

    A, B, C = [], [], []
    vistos = set()
    vistos_c = set()
    for i in range(n5):
        if not en(i) or not valido[i] or (t5[i] + M5) % 3_600_000:
            continue
        s, x1, y1, sl, sig = z["s"][i], z["x1"][i], z["y1"][i], z["slope"][i], sig5[i]
        tc = t5[i] + M5
        D = s * (lc5[i] - (y1 + sl * (tc / M5 - x1))) / sig
        if not (DMIN <= D <= DMAX):
            continue
        j = ctrl_idx(i)
        if j is None:
            continue
        sj = sig5[j]
        tcj = t5[j] + M5
        slj = sl * sj / sig
        y1j = lc5[j] - s * D * sj                         # recta control en tcj, misma distancia y pendiente en sigma
        x1j = tcj / M5
        e = evento_toque(Lh, Ll, tm, m_after(i), s, x1, y1, sl, lc5[i], sig)
        ec = evento_toque(Lh, Ll, tm, m_after(j), s, x1j, y1j, slj, lc5[j], sj)
        dia = int(t5[i] // DAY)
        A.append((dia, t5[i], e[0], e[1], ec[0], ec[1]))
        if e[2] >= 0 and ec[2] >= 0 and (z["id"][i], e[2]) not in vistos and (-z["id"][i], ec[2]) not in vistos_c:
            vistos.add((z["id"][i], e[2]))
            vistos_c.add((-z["id"][i], ec[2]))
            r = evento_reaccion(Lh, Ll, Lc, tm, e[2], s, x1, y1, sl, sig)
            rc = evento_reaccion(Lh, Ll, Lc, tm, ec[2], s, x1j, y1j, slj, sj)
            B.append((dia, t5[i], r[0], r[1], rc[0], rc[1], r[2], rc[2]))
    # (c) rupturas: primer cierre 5m roto de cada línea
    roto = (z["roto"] == 1) & np.isfinite(sig5)
    prev = np.r_[False, roto[:-1]] & (np.r_[np.nan, z["id"][:-1]] == z["id"])
    for i in np.flatnonzero(roto & ~prev):
        if not en(i) or not np.isfinite(r5[i]):
            continue
        s, x1, y1, sl, sig = z["s"][i], z["x1"][i], z["y1"][i], z["slope"][i], sig5[i]
        tc = t5[i] + M5
        D = s * (lc5[i] - (y1 + sl * (tc / M5 - x1))) / sig     # negativo (roto)
        rr = r5[i]
        j = ctrl_idx(i, lambda j: np.isfinite(r5[j]) and np.sign(r5[j]) == np.sign(rr) and 0.8 <= abs(r5[j]) / max(abs(rr), 1e-9) <= 1.25)
        if j is None:
            continue
        sj = sig5[j]
        tcj = t5[j] + M5
        e = evento_ruptura(Lh, Ll, tm, m_after(i), s, x1, y1, sl, lc5[i], sig)
        ec = evento_ruptura(Lh, Ll, tm, m_after(j), s, tcj / M5, lc5[j] - s * D * sj, sl * sj / sig, lc5[j], sj)
        C.append((int(t5[i] // DAY), t5[i], e[0], e[1], ec[0], ec[1]))
    return {"a": np.array(A, float).reshape(-1, 6), "b": np.array(B, float).reshape(-1, 8), "c": np.array(C, float).reshape(-1, 6),
            "dur": duraciones(z, a, b)}


# ---------------- estadística ----------------
def boot_dias(x: np.ndarray, dia: np.ndarray, B: int = 2000, seed: int = 7) -> np.ndarray:
    u, inv = np.unique(dia, return_inverse=True)
    sm = np.bincount(inv, weights=x)
    ct = np.bincount(inv).astype(float)
    rng = np.random.default_rng(seed)
    out = np.empty(B)
    for r in range(B):
        i = rng.integers(0, len(u), len(u))
        out[r] = sm[i].sum() / ct[i].sum()
    return out


def comparar(E: np.ndarray, ok_cols=(3, 5), val_cols=(2, 4)) -> dict:
    """Pareado: solo eventos resueltos en real y control. Diferencia de tasas, IC95 y p bilateral por bootstrap de días."""
    if len(E) == 0:
        return {"n": 0}
    m = (E[:, ok_cols[0]] == 1) & (E[:, ok_cols[1]] == 1)
    E = E[m]
    if len(E) < 30:
        return {"n": int(len(E))}
    d = E[:, val_cols[0]] - E[:, val_cols[1]]
    bs = boot_dias(d, E[:, 0])
    mu = float(d.mean())
    p = float(max((np.abs(bs - bs.mean()) >= abs(mu)).mean(), 1 / len(bs)))     # bilateral, bootstrap centrado (H0: dif 0)
    return {"n": int(len(E)), "real": round(float(E[:, val_cols[0]].mean()), 4), "control": round(float(E[:, val_cols[1]].mean()), 4),
            "dif": round(mu, 4), "ic95": [round(float(np.percentile(bs, 2.5)), 4), round(float(np.percentile(bs, 97.5)), 4)],
            "p": round(p, 5)}


def por_periodo(E: np.ndarray, **kw) -> dict:
    return {nom: comparar(E[(E[:, 1] >= a) & (E[:, 1] < b)], **kw) for nom, a, b in PERIODOS}


def resumen_b_mag(E: np.ndarray) -> dict:
    m = (E[:, 3] == 1) & (E[:, 5] == 1) & np.isfinite(E[:, 6]) & np.isfinite(E[:, 7])
    if m.sum() < 30:
        return {"n": int(m.sum())}
    d = E[m, 6] - E[m, 7]
    bs = boot_dias(d, E[m, 0])
    return {"n": int(m.sum()), "r15_real_sigma": round(float(E[m, 6].mean()), 3), "r15_control_sigma": round(float(E[m, 7].mean()), 3),
            "dif": round(float(d.mean()), 3), "ic95": [round(float(np.percentile(bs, 2.5)), 3), round(float(np.percentile(bs, 97.5)), 3)]}


def pasa_dev(g: dict, per: dict) -> bool:
    if g.get("n", 0) < 30 or "p" not in g:
        return False
    signo = np.sign(g["dif"])
    mismos = sum(1 for v in per.values() if "dif" in v and np.sign(v["dif"]) == signo)
    return g["p"] < ALFA and abs(g["dif"]) >= MIN_EF and (g["ic95"][0] > 0 or g["ic95"][1] < 0) and mismos >= 4


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("modo", choices=("estab", "dev", "final"))
    ap.add_argument("--sym", default="BTCUSDT")
    ap.add_argument("--pruebas", nargs="*", default=[])
    a = ap.parse_args()
    if a.modo == "estab":
        print(json.dumps(estab(a.sym), indent=1))
        return
    if a.modo == "dev":
        E = eventos(a.sym, INI, HOLD)
        out = {}
        for key in ("a", "b", "c"):
            g = comparar(E[key])
            per = por_periodo(E[key])
            out[key] = {"global": g, "por_periodo": per, "pasa_dev": pasa_dev(g, per)}
        out["b_magnitud_r15"] = resumen_b_mag(E["b"])
        d = E["dur"]
        out["d_duracion_h"] = {"n": int(len(d)), "mediana": round(float(np.median(d)), 2), "p25": round(float(np.percentile(d, 25)), 2),
                               "p75": round(float(np.percentile(d, 75)), 2)} if len(d) else {"n": 0}
        out["n_eventos_brutos"] = {k_: int(len(E[k_])) for k_ in ("a", "b", "c")}
        (CACHE / f"trendlines_dev_{a.sym}.json").write_text(json.dumps(out, indent=1))
        print(json.dumps(out, indent=1))
        return
    E = eventos(a.sym, HOLD, FIN)
    out = {}
    for key in a.pruebas:
        g = comparar(E[key])
        dev_sign = json.loads((CACHE / f"trendlines_dev_{a.sym}.json").read_text())[key]["global"]["dif"]
        g["pasa_final"] = bool(g.get("n", 0) >= 30 and "ic95" in g and np.sign(g["dif"]) == np.sign(dev_sign)
                               and (g["ic95"][0] > 0 or g["ic95"][1] < 0))
        out[key] = g
    d = E["dur"]
    out["d_duracion_h"] = {"n": int(len(d)), "mediana": round(float(np.median(d)), 2), "p25": round(float(np.percentile(d, 25)), 2),
                           "p75": round(float(np.percentile(d, 75)), 2)} if len(d) else {"n": 0}
    (CACHE / f"trendlines_final_{a.sym}.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
