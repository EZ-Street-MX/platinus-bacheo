"""Dirección condicionada a eventos raros (1m/5m). Pre-registro y resultados: docs/research/direccion_eventos.md.

python3 -m btcintel.research.eventos_bt conteo   # solo número de eventos (fija umbrales [conteo]; no mira retornos)
python3 -m btcintel.research.eventos_bt dev      # walk-forward 2022-01..2026-05 (BTC + ETH réplica)
python3 -m btcintel.research.eventos_bt final --pruebas A1:15 ...   # holdout 2026-06..2026-11, una sola vez
Convención: velas 1m contiguas (índice de minuto i <-> t0 + i*60 s). Evento al cierre de i; entrada open i+1; salida close i+H.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from .. import volmodel as vm
from ..primer_paso import cargar as cargar_tabla
from .harness import COST

ROOT = Path(__file__).resolve().parents[2]
MIN_MS, DAY_MS = 60_000, 86_400_000
COSTO_RT = 2 * COST                       # 0.12 % ida y vuelta
HS = (15, 60)
UTC = timezone.utc
NY, LON = ZoneInfo("America/New_York"), ZoneInfo("Europe/London")
HOLDOUT = int(datetime(2026, 6, 1, tzinfo=UTC).timestamp() * 1000)
FIN = int(datetime(2026, 12, 1, tzinfo=UTC).timestamp() * 1000)
PERIODOS = [(datetime(y, 1, 1, tzinfo=UTC), datetime(y + 1, 1, 1, tzinfo=UTC)) for y in range(2022, 2026)] + \
           [(datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 6, 1, tzinfo=UTC))]
PERIODOS = [(int(a.timestamp() * 1000), int(b.timestamp() * 1000)) for a, b in PERIODOS]
# Umbrales [conteo] (fijados con `conteo`, solo número de eventos BTC 2021-2025; ver docs)
K5, K1, OI_X = 5.0, 6.0, 0.015
GRID_K5, GRID_K1, GRID_OI = (3, 4, 5, 6), (4, 5, 6, 8), (0.005, 0.01, 0.015, 0.02, 0.03)
VARIANTES = ("A1", "A2", "A3", "A4", "B1", "C1", "C2", "D1", "D2", "D3", "D4", "E1", "E2", "F1")


# ---------------- datos ----------------
def cargar(sym: str) -> dict:
    from ..ml.corto import load_klines
    k = load_klines(sym)
    t = k["t"]
    assert (np.diff(t) == MIN_MS).all(), "velas 1m no contiguas"
    return k


def sigma15_min(k: dict, tabla: dict, sym: str) -> np.ndarray:
    """sigma_15 (HAR de primer_paso, sin factor conformal) conocida ANTES de abrir el minuto j (bloque 5m cerrado previo)."""
    m = tabla["simbolos"][sym]["har"]["15"]
    blk = vm.block_arrays({"t": k["t"], "h": k["h"], "l": k["l"], "c": k["c"]})
    X = vm.har_features(blk["rv"])
    s = np.sqrt(vm.har_pred(X, m) * m["h"])
    bad = ~np.isfinite(X).all(1) | (X[:, 1:] <= math.log(1e-12)).any(1)
    s[bad] = np.nan
    n = len(k["c"])
    b = np.arange(n) // vm.BLOCK - 1
    out = np.full(n, np.nan)
    ok = b >= 0
    out[ok] = s[b[ok]]
    return out


def oi_serie(sym: str, t0: int, n: int) -> np.ndarray:
    """OI por minuto-índice del instante τ (múltiplo de 5 min); NaN si falta o <= 0."""
    z = np.load(ROOT / "data" / "hist" / "posicionamiento" / f"{sym}_metrics.npz")
    t, oi = z["t"], z["oi"].astype(float)
    ok = (oi > 0) & np.isfinite(oi) & (t % 300_000 == 0)
    t, oi = t[ok], oi[ok]
    t, u = np.unique(t, return_index=True)
    oi = oi[u]
    out = np.full(n + 1, np.nan)
    j = (t - t0) // MIN_MS
    s = (j >= 0) & (j <= n)
    out[j[s]] = oi[s]
    return out


def _idx(t0: int, dt: datetime) -> int:
    return int((dt.timestamp() * 1000 - t0) // MIN_MS)


def _dias(t0: int, n: int):
    d = datetime.fromtimestamp(t0 / 1000, UTC).date()
    fin = datetime.fromtimestamp((t0 + n * MIN_MS) / 1000, UTC).date()
    while d < fin:
        yield d
        d += timedelta(days=1)


# ---------------- eventos crudos: (i, d0, extra) ----------------
def ev_extremo(k, sig, kk: float, w: int):
    c = k["c"]
    r = np.full(len(c), np.nan)
    r[w:] = np.log(c[w:] / c[:-w])
    s = np.full(len(c), np.nan)
    s[w:] = sig[1:len(c) - w + 1] * math.sqrt(w / 15)      # sigma antes de abrir el minuto i-w+1
    i = np.flatnonzero(np.abs(r) >= kk * s)
    return i, np.sign(r[i]).astype(int)


def extra_A(k, i, d0):
    v, h, l, c = k["v"], k["h"], k["l"], k["c"]
    cs = np.concatenate([[0.0], np.cumsum(v)])
    j = np.clip(i, 1445, None)
    vol5 = cs[j + 1] - cs[j - 4]
    base = (cs[j - 4] - cs[j - 1444]) / 288
    rel = np.where(i >= 1445, vol5 / np.maximum(base, 1e-12), np.nan)
    rng = h[i] - l[i]
    mecha = np.where(d0 > 0, h[i] - c[i], c[i] - l[i]) / np.where(rng > 0, rng, np.nan)
    return rel, mecha >= 0.5


def ev_oi(k, sig, oi, x: float):
    c, n = k["c"], len(k["c"])
    tau = np.arange(15, n - 5, 5)                 # índice del instante τ (inicio del minuto τ)
    tau = tau[(k["t"][tau] % 300_000) == 0]
    doi = oi[tau] / oi[tau - 15] - 1
    m = tau - 1                                   # vela cuyo cierre es τ
    r15 = np.log(c[m] / c[m - 15])
    s = sig[m - 14]
    ok = np.isfinite(doi) & (doi <= -x) & (np.abs(r15) >= 2 * s)
    return m[ok] + 5, np.sign(r15[ok]).astype(int)   # disponible en τ+5 min


def _barrido(k, i0: int, i1: int, nivel: float, lado: int, s0: int, s1: int):
    """lado +1: barrido de máximo (high > nivel y cierre de vuelta < nivel en <= 30 min). Devuelve índice o None."""
    h, l, c = k["h"], k["l"], k["c"]
    seg = h[s0:s1] > nivel if lado > 0 else l[s0:s1] < nivel
    if not seg.any():
        return None
    j = s0 + int(np.argmax(seg))
    cc = c[j:min(j + 31, len(c))]
    back = cc < nivel if lado > 0 else cc > nivel
    return j + int(np.argmax(back)) if back.any() else None


def ev_barridos(k, sesion: bool):
    t0, n = int(k["t"][0]), len(k["c"])
    I, D = [], []
    for d in list(_dias(t0, n))[1:]:
        a = _idx(t0, datetime(d.year, d.month, d.day, tzinfo=UTC))
        if a + 1440 > n:
            break
        if sesion:
            ref0, ref1, s0, s1 = a, a + 480, a + 480, a + 1200
        else:
            ref0, ref1, s0, s1 = a - 1440, a, a, a + 1440
        hi, lo = k["h"][ref0:ref1].max(), k["l"][ref0:ref1].min()
        for lado, niv in ((1, hi), (-1, lo)):
            j = _barrido(k, ref0, ref1, niv, lado, s0, s1)
            if j is not None:
                I.append(j)
                D.append(-lado)
    o = np.argsort(I, kind="stable")
    return np.asarray(I, int)[o], np.asarray(D, int)[o]


def _laborables(t0, n, tz, hh, mm):
    for d in _dias(t0, n):
        if d.weekday() < 5:
            yield _idx(t0, datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz))


def ev_apertura(k, tz, hh, mm, w=15):
    o, c, n = k["o"], k["c"], len(k["c"])
    I, D = [], []
    for j0 in _laborables(int(k["t"][0]), n, tz, hh, mm):
        if j0 < 0 or j0 + w >= n:
            continue
        r = math.log(c[j0 + w - 1] / o[j0])
        if r != 0:
            I.append(j0 + w - 1)
            D.append(int(np.sign(r)))
    return np.asarray(I, int), np.asarray(D, int)


def ev_cierre(k, minutos: int):
    o, c, t = k["o"], k["c"], k["t"]
    i = np.flatnonzero(((t + MIN_MS) % (minutos * MIN_MS)) == 0)
    i = i[i >= minutos - 1]
    r = np.log(c[i] / o[i - minutos + 1])
    ok = r != 0
    return i[ok], np.sign(r[ok]).astype(int)


def ev_macro(k, sig, hh, mm, kk=2.0):
    o, c, n = k["o"], k["c"], len(k["c"])
    I, D = [], []
    for j0 in _laborables(int(k["t"][0]), n, NY, hh, mm):
        if j0 < 1 or j0 + 5 >= n or not np.isfinite(sig[j0]):
            continue
        r = math.log(c[j0 + 4] / o[j0])
        if abs(r) >= kk * sig[j0] * math.sqrt(5 / 15):
            I.append(j0 + 4)
            D.append(int(np.sign(r)))
    return np.asarray(I, int), np.asarray(D, int)


def ev_cme(k):
    c, n, t0 = k["c"], len(k["c"]), int(k["t"][0])
    I, D = [], []
    for d in _dias(t0, n):
        if d.weekday() != 4:
            continue
        jf = _idx(t0, datetime(d.year, d.month, d.day, 17, 0, tzinfo=NY)) - 1
        s = d + timedelta(days=2)
        jr = _idx(t0, datetime(s.year, s.month, s.day, 18, 0, tzinfo=NY)) - 1
        if jf < 0 or jr + 1 >= n:
            continue
        g = math.log(c[jr] / c[jf])
        if g != 0:
            I.append(jr)
            D.append(-int(np.sign(g)))
    return np.asarray(I, int), np.asarray(D, int)


def eventos(var: str, k, sig, oi=None, umbrales=None):
    u = umbrales or {"K5": K5, "K1": K1, "OI_X": OI_X}
    if var in ("A1", "A2", "A3"):
        return ev_extremo(k, sig, u["K5"], 5)
    if var == "A4":
        return ev_extremo(k, sig, u["K1"], 1)
    if var == "B1":
        return ev_oi(k, sig, oi, u["OI_X"])
    if var in ("C1", "C2"):
        return ev_barridos(k, var == "C2")
    if var == "D1":
        return ev_apertura(k, NY, 9, 30)
    if var == "D2":
        return ev_apertura(k, LON, 8, 0)
    if var == "D3":
        return ev_cierre(k, 240)
    if var == "D4":
        return ev_cierre(k, 1440)
    if var == "E1":
        return ev_macro(k, sig, 8, 30)
    if var == "E2":
        return ev_macro(k, sig, 14, 0)
    if var == "F1":
        return ev_cme(k)
    raise ValueError(var)


def sin_solape(i: np.ndarray, H: int) -> np.ndarray:
    """Máscara: conserva un evento solo si i > salida del último conservado (i_prev + H)."""
    keep = np.zeros(len(i), bool)
    last = -10 ** 12
    for j, x in enumerate(i):
        if x > last + H:
            keep[j] = True
            last = x
    return keep


# ---------------- evaluación ----------------
def control(k, sig, ent: np.ndarray, d: np.ndarray, H: int, todas_ent: np.ndarray, lim: tuple[int, int],
            rng, m: int = 10, intentos: int = 80) -> np.ndarray:
    """Media de d*ret bruto en minutos emparejados (±15 d, hora ±90 min, sigma ×[0.8,1.25], fuera de ±(H+5) de entradas)."""
    o, c, n = k["o"], k["c"], len(k["c"])
    ne = len(ent)
    dd = rng.integers(-15, 16, (ne, intentos))
    mm = rng.integers(-90, 91, (ne, intentos))
    cand = ent[:, None] + dd * 1440 + mm
    a, b = lim
    ok = (cand >= a) & (cand + H - 1 < min(b, n))
    cc = np.clip(cand, 0, n - H)
    s0 = sig[ent][:, None]
    rat = sig[cc] / s0
    ok &= np.isfinite(rat) & (rat >= 0.8) & (rat <= 1.25)
    te = np.sort(todas_ent)
    p = np.searchsorted(te, cc)
    dist = np.minimum(np.abs(cc - te[np.clip(p, 0, len(te) - 1)]), np.abs(cc - te[np.clip(p - 1, 0, len(te) - 1)]))
    ok &= dist > H + 5
    r = np.log(c[cc + H - 1] / o[cc])
    rank = np.cumsum(ok, 1)
    use = ok & (rank <= m)
    cnt = use.sum(1)
    mean = np.where(cnt >= 3, (r * use).sum(1) / np.maximum(cnt, 1), np.nan)
    return d * mean


def boot_p(x: np.ndarray, grupos: np.ndarray, B: int = 5000, seed: int = 11) -> tuple[float, float, float]:
    """(media, p unilateral H0 media <= 0, ancho IC95/2) por bootstrap de bloques (grupos = semana)."""
    ok = np.isfinite(x)
    x, grupos = x[ok], grupos[ok]
    if len(x) < 5:
        return float("nan"), float("nan"), float("nan")
    u, inv = np.unique(grupos, return_inverse=True)
    s = np.bincount(inv, x)
    cn = np.bincount(inv).astype(float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(u), (B, len(u)))
    bm = s[idx].sum(1) / cn[idx].sum(1)
    obs = float(x.mean())
    p = (1 + np.sum(bm - obs >= obs)) / (B + 1)
    lo, hi = np.percentile(bm, [2.5, 97.5])
    return obs, float(p), float((hi - lo) / 2)


def evaluar(var: str, H: int, k, sig, oi, rng, fase: str = "dev", umbrales=None) -> dict:
    n, t = len(k["c"]), k["t"]
    t0 = int(t[0])
    i, d0 = eventos(var, k, sig, oi, umbrales)
    if var in ("A2", "A3"):
        rel, mecha = extra_A(k, i, d0)
    keep = (i + H < n) & np.isfinite(sig[np.clip(i + 1, 0, n - 1)])
    i, d0 = i[keep], d0[keep]
    if var in ("A2", "A3"):
        rel, mecha = rel[keep], mecha[keep]
    ks = sin_solape(i, H)
    i, d0 = i[ks], d0[ks]
    if var in ("A2", "A3"):
        rel, mecha = rel[ks], mecha[ks]
    ent = i + 1
    te = t[ent]
    ts = t[i + H] + MIN_MS
    g = d0 * np.log(k["c"][i + H] / k["o"][ent])          # bruto en dirección base d0
    per = PERIODOS if fase == "dev" else [(HOLDOUT, FIN)]
    lim = (0, (HOLDOUT - t0) // MIN_MS) if fase == "dev" else ((HOLDOUT - t0) // MIN_MS, n)
    filas, R, C, W, Y = [], [], [], [], []
    for a, b in per:
        tr = ts < a - DAY_MS
        sel = (te >= a) & (te < b)
        if var == "A2":
            if tr.sum() < 30:
                continue
            cut = np.nanmedian(rel[tr])
            tr &= rel >= cut
            sel &= rel >= cut
        if var == "A3":
            tr &= mecha
            sel &= mecha
        if tr.sum() < 30 or sel.sum() == 0:
            filas.append({"periodo": _f(a), "n": int(sel.sum()), "omitido": "entrenamiento < 30"})
            continue
        sY = 1 if g[tr].mean() >= 0 else -1
        net = sY * g[sel] - COSTO_RT
        dd = sY * d0[sel]
        ctl = control(k, sig, ent[sel], dd, H, ent, lim, rng)
        R.append(net)
        C.append(sY * g[sel] - ctl)
        W.append(te[sel] // (7 * DAY_MS))
        Y.append(te[sel])
        filas.append({"periodo": _f(a), "n": int(sel.sum()), "signo": "continuación" if sY > 0 else "reversión",
                      "neto_pct": round(100 * float(net.mean()), 4)})
    if not R:
        return {"var": var, "H": H, "n": 0, "periodos": filas}
    R, C, W, Y = map(np.concatenate, (R, C, W, Y))
    m, p, ic = boot_p(R, W)
    mc, pc, icc = boot_p(C, W)
    anos = (Y // 1000).astype("datetime64[s]").astype("datetime64[Y]").astype(int) + 1970
    ua, na = np.unique(anos, return_counts=True)
    return {"var": var, "H": H, "n": int(len(R)), "neto_pct": round(100 * m, 4), "bruto_pct": round(100 * (m + COSTO_RT), 4),
            "ic95_pct": round(100 * ic, 4), "p": round(p, 5), "dif_control_pct": round(100 * mc, 4), "p_control": round(pc, 5),
            "acierto": round(float(np.mean(R + COSTO_RT > 0)), 4),
            "periodos_pos": int(sum(1 for f in filas if f.get("neto_pct", -1) > 0)),
            "n_por_ano": {int(a): int(b) for a, b in zip(ua, na)}, "periodos": filas}


def _f(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m")


def conteo() -> dict:
    """Número de eventos por año (BTC, 2021-2025, sin solape H=15) en las rejillas [conteo]. No calcula retornos."""
    k = cargar("BTCUSDT")
    sig = sigma15_min(k, cargar_tabla(), "BTCUSDT")
    oi = oi_serie("BTCUSDT", int(k["t"][0]), len(k["c"]))
    anos = (k["t"] // 1000).astype("datetime64[s]").astype("datetime64[Y]").astype(int) + 1970
    out = {}

    def cuenta(i):
        i = i[sin_solape(i, 15)]
        a = anos[i]
        return {int(y): int((a == y).sum()) for y in range(2021, 2026)}
    for kk in GRID_K5:
        out[f"A k5={kk}"] = cuenta(ev_extremo(k, sig, kk, 5)[0])
    for kk in GRID_K1:
        out[f"A4 k1={kk}"] = cuenta(ev_extremo(k, sig, kk, 1)[0])
    for x in GRID_OI:
        out[f"B1 x={x}"] = cuenta(ev_oi(k, sig, oi, x)[0])
    cov = {}
    for y in range(2021, 2026):
        sel = anos[::5] == y
        cov[y] = round(float(np.isfinite(oi[:-1][::5][sel]).mean()), 3)
    out["cobertura_oi"] = cov
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("fase", choices=("conteo", "dev", "final"))
    ap.add_argument("--pruebas", nargs="*", default=None, help="final: VAR:H llevadas del desarrollo")
    ap.add_argument("--simbolos", nargs="*", default=["BTCUSDT", "ETHUSDT"])
    a = ap.parse_args(argv)
    if a.fase == "conteo":
        print(json.dumps(conteo(), indent=1))
        return 0
    tabla = cargar_tabla()
    res = {}
    pruebas = [(v, h) for v in VARIANTES for h in HS] if a.fase == "dev" else \
        [(p.split(":")[0], int(p.split(":")[1])) for p in (a.pruebas or [])]
    for sym in a.simbolos:
        k = cargar(sym)
        sig = sigma15_min(k, tabla, sym)
        oi = oi_serie(sym, int(k["t"][0]), len(k["c"]))
        rng = np.random.default_rng(5)
        res[sym] = []
        for v, h in pruebas:
            r = evaluar(v, h, k, sig, oi, rng, a.fase)
            res[sym].append(r)
            print(sym, v, h, {kk: r.get(kk) for kk in ("n", "neto_pct", "bruto_pct", "p", "dif_control_pct", "p_control",
                                                        "periodos_pos", "n_por_ano")}, flush=True)
    out = ROOT / "data" / f"eventos_{a.fase}.json"
    out.write_text(json.dumps(res, indent=1))
    print("->", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
