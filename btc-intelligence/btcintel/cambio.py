"""Marcas de "posible cambio" (giro) sobre velas 1m CERRADAS. Pre-registro, medida y veredicto: docs/research/cambio.md.

Funciones puras (numpy). Los MISMOS detectores se usan en vivo (engine) y en la prueba (`research/cambio_bt.py`).
lado: TECHO = -1 (posible techo, giro bajista), PISO = +1 (posible piso, giro alcista).
Qué se muestra y con qué texto lo decide `validated/cambio.json` (escrito por la prueba); sin ese archivo solo la confluencia
como "marca visual, sin ventaja comprobada".
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

TECHO, PISO = -1, 1
PIV = 3                       # pivote: estricto frente a 3 velas previas, >= / <= las 3 siguientes (se conoce en j+3)
DEDUP = 3                     # un tipo no se repite con el mismo lado en 3 velas
TIPOS_BASE = ("sar", "div", "mecha", "climax", "choch")
TIPOS = TIPOS_BASE + ("conf",)
NOMBRE = {"sar": "giro del SAR", "div": "divergencia RSI", "mecha": "mecha de rechazo en nivel", "climax": "clímax de volumen",
          "choch": "ruptura de estructura (CHoCH)", "conf": "confluencia de señales"}
LADO_TXT = {TECHO: "posible techo", PISO: "posible piso"}
DAY_MS, WEEK_BIG = 86_400_000, 1e7
VALIDADO = Path(__file__).resolve().parent / "validated" / "cambio.json"


# ---------------- indicadores ----------------
def sar_giros(h, l, c, step: float = 0.02, mx: float = 0.2) -> np.ndarray:
    """Giro del Parabolic SAR en la vela i (mismo algoritmo que web/app.js calcSar): -1 pasa a bajista (techo), +1 a alcista."""
    n = len(c)
    out = np.zeros(n, np.int8)
    if n < 3:
        return out
    h, l, c = list(map(float, h)), list(map(float, l)), list(map(float, c))
    up = c[1] >= c[0]
    sar = l[0] if up else h[0]
    ep = h[1] if up else l[1]
    af = step
    for i in range(1, n):
        if up:
            if l[i] < sar:
                up, sar, ep, af = False, ep, l[i], step
                out[i] = TECHO
            else:
                if h[i] > ep:
                    ep, af = h[i], min(mx, af + step)
                sar = min(sar + af * (ep - sar), l[i - 1], l[i])
        else:
            if h[i] > sar:
                up, sar, ep, af = True, ep, h[i], step
                out[i] = PISO
            else:
                if l[i] < ep:
                    ep, af = l[i], min(mx, af + step)
                sar = max(sar + af * (ep - sar), h[i - 1], h[i])
    return out


def rsi(c, n: int = 14) -> np.ndarray:
    """RSI de Wilder; NaN en las primeras n velas."""
    c = np.asarray(c, float)
    out = np.full(len(c), np.nan)
    if len(c) <= n:
        return out
    d = np.diff(c)
    g, p = np.maximum(d, 0.0).tolist(), np.maximum(-d, 0.0).tolist()
    ag, al = sum(g[:n]) / n, sum(p[:n]) / n
    a = 1.0 / n
    vals = [0.0] * len(d)
    vals[n - 1] = 100.0 if al == 0 else 100.0 - 100.0 / (1.0 + ag / al)
    for k in range(n, len(d)):
        ag += a * (g[k] - ag)
        al += a * (p[k] - al)
        vals[k] = 100.0 if al == 0 else 100.0 - 100.0 / (1.0 + ag / al)
    out[n:] = vals[n - 1:]
    return out


def pivotes(h, l, L: int = PIV) -> tuple[np.ndarray, np.ndarray]:
    """Índices j de pivotes máximo y mínimo (confirmados al cierre de j+L)."""
    from numpy.lib.stride_tricks import sliding_window_view as swv
    h, l = np.asarray(h, float), np.asarray(l, float)
    n = len(h)
    if n < 2 * L + 1:
        return np.zeros(0, int), np.zeros(0, int)
    wh, wl = swv(h, L).max(1), swv(l, L).min(1)          # w[k] = ext de x[k:k+L]
    j = np.arange(L, n - L)
    ph = j[(h[j] > wh[j - L]) & (h[j] >= wh[j + 1])]
    pl = j[(l[j] < wl[j - L]) & (l[j] <= wl[j + 1])]
    return ph, pl


def mediana_prev(x, w: int = 60, chunk: int = 200_000) -> np.ndarray:
    """out[i] = mediana de x[i-w..i-1] (sin incluir i); NaN si i < w."""
    from numpy.lib.stride_tricks import sliding_window_view as swv
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    if len(x) <= w:
        return out
    v = swv(x[:-1], w)                                    # v[k] = x[k:k+w] -> mediana previa de i = k+w
    for a in range(0, len(v), chunk):
        out[w + a: w + a + len(v[a:a + chunk])] = np.median(v[a:a + chunk], axis=1)
    return out


def niveles_semana(t, h, l) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Por vela i: máx/mín de la semana UTC (lunes 00:00) en curso ANTES de i, y máx/mín de la semana anterior completa."""
    t, h, l = np.asarray(t, np.int64), np.asarray(h, float), np.asarray(l, float)
    n = len(t)
    nan = np.full(n, np.nan)
    if n == 0:
        return nan, nan, nan, nan
    wid = (t // DAY_MS + 3) // 7
    seg = np.r_[0, np.cumsum(np.diff(wid) != 0)]
    off = seg * WEEK_BIG
    cmax = np.maximum.accumulate(h + off) - off
    cmin = -(np.maximum.accumulate(-l + off) - off)
    first = np.r_[True, seg[1:] != seg[:-1]]
    wh, wl = nan.copy(), nan.copy()
    wh[1:], wl[1:] = cmax[:-1], cmin[:-1]
    wh[first], wl[first] = np.nan, np.nan
    last = np.r_[seg[1:] != seg[:-1], True]
    smax, smin, swid = cmax[last], cmin[last], wid[last]
    ph, pl = nan.copy(), nan.copy()
    k = seg - 1
    ok = (k >= 0)
    ok[ok] &= swid[k[ok]] == wid[ok] - 1
    ph[ok], pl[ok] = smax[k[ok]], smin[k[ok]]
    return wh, wl, ph, pl


# ---------------- detectores (cada uno devuelve un array int8 por vela: 0, TECHO o PISO) ----------------
def _dedup(sig: np.ndarray, gap: int = DEDUP) -> np.ndarray:
    out = np.zeros_like(sig)
    for lado in (TECHO, PISO):
        last = -10 ** 9
        for i in np.flatnonzero(sig == lado):
            if i - last >= gap:
                out[i] = lado
                last = i
    return out


def det_div(h, l, c, L: int = PIV) -> np.ndarray:
    r = rsi(c)
    h, l = np.asarray(h, float), np.asarray(l, float)
    out = np.zeros(len(c), np.int8)
    ph, pl = pivotes(h, l, L)
    for P, x, lado in ((ph, h, TECHO), (pl, l, PISO)):
        if len(P) < 2:
            continue
        j1, j2 = P[:-1], P[1:]
        g = j2 - j1
        ok = (g >= 5) & (g <= 60) & np.isfinite(r[j1]) & np.isfinite(r[j2])
        if lado == TECHO:
            ok &= (x[j2] > x[j1]) & (r[j2] < r[j1]) & (r[j1] >= 60)
        else:
            ok &= (x[j2] < x[j1]) & (r[j2] > r[j1]) & (r[j1] <= 40)
        i = j2[ok] + L
        out[i[i < len(c)]] = lado
    return out


def det_mecha(o, h, l, c, v, sigma, niveles: list, med_v=None, med_r=None) -> np.ndarray:
    """niveles: lista de arrays (o escalares) de precio por vela; NaN = sin nivel."""
    o, h, l, c, v = (np.asarray(x, float) for x in (o, h, l, c, v))
    rg = h - l
    med_v = mediana_prev(v) if med_v is None else med_v
    med_r = mediana_prev(rg) if med_r is None else med_r
    tol = 0.1 * np.asarray(sigma, float) * c
    with np.errstate(invalid="ignore"):
        base = (rg > 0) & (rg >= med_r) & (v >= 2 * med_v) & np.isfinite(tol)
        up_w, lo_w = h - np.maximum(o, c), np.minimum(o, c) - l
        te, pi = np.zeros(len(c), bool), np.zeros(len(c), bool)
        for N in niveles:
            N = np.broadcast_to(np.asarray(N, float), c.shape)
            te |= (h >= N - tol) & (c < N)
            pi |= (l <= N + tol) & (c > N)
        te &= base & (up_w >= 0.6 * rg)
        pi &= base & (lo_w >= 0.6 * rg)
    out = np.zeros(len(c), np.int8)
    out[pi] = PISO
    out[te] = TECHO
    out[te & pi] = 0
    return out


def det_climax(o, h, l, c, v, med_v=None, med_r=None) -> np.ndarray:
    o, h, l, c, v = (np.asarray(x, float) for x in (o, h, l, c, v))
    rg = h - l
    med_v = mediana_prev(v) if med_v is None else med_v
    med_r = mediana_prev(rg) if med_r is None else med_r
    with np.errstate(invalid="ignore"):
        ok = (v >= 3 * med_v) & (rg >= 2 * med_r) & (med_r > 0)
    out = np.zeros(len(c), np.int8)
    out[ok & (c > o)] = TECHO
    out[ok & (c < o)] = PISO
    return out


def det_choch(h, l, c, L: int = PIV) -> np.ndarray:
    h, l, c = (np.asarray(x, float) for x in (h, l, c))
    n = len(c)
    out = np.zeros(n, np.int8)
    ph, pl = pivotes(h, l, L)
    if len(ph) < 2 or len(pl) < 2:
        return out
    i = np.arange(n)
    kh = np.searchsorted(ph + L, i, "right") - 1
    kl = np.searchsorted(pl + L, i, "right") - 1
    ok = (kh >= 1) & (kl >= 1)
    H1, H0 = np.where(ok, h[ph[np.maximum(kh, 0)]], np.nan), np.where(ok, h[ph[np.maximum(kh - 1, 0)]], np.nan)
    L1, L0 = np.where(ok, l[pl[np.maximum(kl, 0)]], np.nan), np.where(ok, l[pl[np.maximum(kl - 1, 0)]], np.nan)
    with np.errstate(invalid="ignore"):
        sube, baja = (H1 > H0) & (L1 > L0), (H1 < H0) & (L1 < L0)
        bt = ok & sube & (c < L1)                         # rompe el último pivote mínimo en estructura alcista
        bp = ok & baja & (c > H1)
    for sel, k, lado in ((bt, kl, TECHO), (bp, kh, PISO)):
        idx = np.flatnonzero(sel)
        if len(idx):
            _, first = np.unique(k[idx], return_index=True)   # una vez por pivote
            out[idx[first]] = lado
    return out


def det_conf(sigs: dict, w: int = 3) -> np.ndarray:
    """≥ 2 tipos distintos con el mismo lado en las velas i-w+1..i."""
    n = len(next(iter(sigs.values())))
    out = np.zeros(n, np.int8)
    for lado in (TECHO, PISO):
        cnt = np.zeros(n, int)
        for s in sigs.values():
            e = (s == lado).astype(int)
            cs = np.cumsum(e)
            win = cs - np.r_[np.zeros(w, int), cs[:-w]] if n > w else cs
            cnt += win > 0
        out[(cnt >= 2) & (out == 0)] = lado
    return _dedup(out)


def detectar(bars: dict, sigma, niveles_extra: list | None = None, previo: dict | None = None) -> dict:
    """Todas las señales por vela. bars: arrays t,o,h,l,c,v de velas 1m CERRADAS (contiguas).
    sigma: sigma_15 log (escalar o array por vela). niveles_extra: precios adicionales (p.ej. nivel_clave en vivo).
    previo: velas cerradas de mayor temporalidad (t,h,l) ANTERIORES a bars, solo para completar los niveles semanales."""
    t = np.asarray(bars["t"], np.int64)
    o, h, l, c, v = (np.asarray(bars[k], float) for k in ("o", "h", "l", "c", "v"))
    n = len(c)
    if previo is not None and len(previo.get("t", [])):
        pt = np.asarray(previo["t"], np.int64)
        m = pt < (t[0] if n else 0)
        tt = np.r_[pt[m], t]
        wh, wl, pwh, pwl = (x[-n:] for x in niveles_semana(tt, np.r_[np.asarray(previo["h"], float)[m], h],
                                                             np.r_[np.asarray(previo["l"], float)[m], l]))
    else:
        wh, wl, pwh, pwl = niveles_semana(t, h, l)
    rg = h - l
    med_v, med_r = mediana_prev(v), mediana_prev(rg)
    niv = [wh, wl, pwh, pwl] + [float(x) for x in (niveles_extra or []) if x is not None and x == x]
    sig = {"sar": sar_giros(h, l, c), "div": det_div(h, l, c), "mecha": det_mecha(o, h, l, c, v, sigma, niv, med_v, med_r),
           "climax": det_climax(o, h, l, c, v, med_v, med_r), "choch": det_choch(h, l, c)}
    sig = {k: _dedup(s) for k, s in sig.items()}
    sig["conf"] = det_conf(sig)
    return sig


# ---------------- vista en vivo ----------------
def cargar_validado(path: Path | None = None) -> dict | None:
    try:
        return json.loads(Path(path or VALIDADO).read_text())
    except (OSError, ValueError):
        return None


def marcas(bars: dict, sigma, nivel_clave: float | None = None, previo: dict | None = None, validado: dict | None = None,
           max_velas: int = 180, max_marcas: int = 10) -> list[dict]:
    """Marcas recientes {t, precio, tipo, lado, texto, medido} (las más recientes al final).
    Solo tipos aprobados en validated/cambio.json; sin aprobados, solo "conf" como marca visual sin ventaja."""
    if bars is None or len(bars.get("c", [])) < 80:
        return []
    val = validado if validado is not None else (cargar_validado() or {})
    mostrar = [k for k in (val.get("mostrar") or []) if k in TIPOS]
    etiquetas = val.get("etiquetas") or {}
    if not mostrar:
        mostrar = ["conf"]
    sig = detectar(bars, sigma if sigma is not None else np.nan, [nivel_clave] if nivel_clave else None, previo)
    t, h, l = np.asarray(bars["t"], np.int64), np.asarray(bars["h"], float), np.asarray(bars["l"], float)
    n, out = len(t), []
    for k in mostrar:
        et = etiquetas.get(k) or {}
        medido = bool(et.get("ventaja"))
        txt = et.get("texto") or "marca visual, sin ventaja comprobada"
        for i in np.flatnonzero(sig[k][max(0, n - max_velas):]) + max(0, n - max_velas):
            lado = int(sig[k][i])
            out.append({"t": int(t[i]), "precio": round(float(h[i] if lado == TECHO else l[i]), 2), "tipo": k,
                        "lado": LADO_TXT[lado], "texto": f"{LADO_TXT[lado].capitalize()} ({NOMBRE[k]}). {txt[:1].upper()}{txt[1:]}.", "medido": medido})
    out.sort(key=lambda m: m["t"])
    return out[-max_marcas:]
