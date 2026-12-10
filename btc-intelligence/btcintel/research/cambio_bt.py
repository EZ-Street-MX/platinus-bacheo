"""Validación de las marcas de giro de `btcintel/cambio.py`. Pre-registro y resultados: docs/research/cambio.md.

python3 -m btcintel.research.cambio_bt dev                 # walk-forward 2022-01..2026-05, BTC + ETH réplica
python3 -m btcintel.research.cambio_bt final --tipos a b   # holdout 2026-06..2026-11, una sola vez, solo las que pasaron dev
Señal al cierre de la vela i; barreras ±k·sigma_15 desde c_i, ventana 60 min; control emparejado (hora, sigma, tendencia previa).
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import date
from pathlib import Path

import numpy as np

from .. import cambio as cb
from ..primer_paso import cargar as cargar_tabla
from .eventos_bt import FIN, HOLDOUT, MIN_MS, PERIODOS, ROOT, boot_p, cargar, sigma15_min

K = 1.0
HMAX = 60
COSTO_RT = 0.0012
ALPHA_DEV = 0.05 / len(cb.TIPOS)
BINS = (0.5, 1.0, 2.0)
WEEK_MS = 7 * 86_400_000
OUT_DEV = ROOT / "data" / "cambio_dev.json"
OUT_FINAL = ROOT / "data" / "cambio_final.json"


def resultados(k: dict, s: np.ndarray, kk: float = K, H: int = HMAX):
    """Por minuto i: Y = +1 toca primero arriba, -1 abajo, 0 ambas en la misma vela, 2 ninguna; precio de salida para operar."""
    h, l, c = k["h"], k["l"], k["c"]
    n = len(c)
    U, D = c * np.exp(kk * s), c * np.exp(-kk * s)
    Y = np.full(n, 2, np.int8)
    Y[~np.isfinite(s)] = 2
    pend = np.isfinite(s).copy()
    pend[n - H:] = False
    idx = np.flatnonzero(pend)
    for j in range(1, H + 1):
        if not len(idx):
            break
        up, dn = h[idx + j] >= U[idx], l[idx + j] <= D[idx]
        Y[idx[up & dn]] = 0
        Y[idx[up & ~dn]] = 1
        Y[idx[dn & ~up]] = -1
        idx = idx[~(up | dn)]
    valid = np.isfinite(s)
    valid[n - H:] = False
    return Y, U, D, valid


def tendencia_previa(c: np.ndarray, s: np.ndarray) -> np.ndarray:
    """Código de tendencia previa: signo(r15) * (1 + tramo de |r15|/sigma); 0 si no hay dato."""
    r = np.full(len(c), np.nan)
    r[15:] = np.log(c[15:] / c[:-15])
    with np.errstate(invalid="ignore", divide="ignore"):
        z = np.abs(r) / s
    code = (np.sign(r) * (1 + np.digitize(z, BINS))).astype(float)
    code[~np.isfinite(z) | (r == 0)] = 0
    return code.astype(np.int8)


def control(ev, g, todas, Y, s, tp, lim, rng, m: int = 10, intentos: int = 80) -> np.ndarray:
    """Media de giro (Y == g) en minutos emparejados: ±15 d, hora ±90 min, sigma ×[0.8,1.25], misma tendencia previa."""
    n = len(Y)
    ne = len(ev)
    cand = ev[:, None] + rng.integers(-15, 16, (ne, intentos)) * 1440 + rng.integers(-90, 91, (ne, intentos))
    a, b = lim
    ok = (cand >= a) & (cand < b)
    cc = np.clip(cand, 0, n - 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        rat = s[cc] / s[ev][:, None]
    ok &= np.isfinite(rat) & (rat >= 0.8) & (rat <= 1.25) & (tp[cc] == tp[ev][:, None]) & (tp[ev][:, None] != 0)
    ok &= (Y[cc] == 1) | (Y[cc] == -1)
    te = np.sort(todas)
    p = np.searchsorted(te, cc)
    dist = np.minimum(np.abs(cc - te[np.clip(p, 0, len(te) - 1)]), np.abs(cc - te[np.clip(p - 1, 0, len(te) - 1)]))
    ok &= dist > 2
    use = ok & (np.cumsum(ok, 1) <= m)
    cnt = use.sum(1)
    gir = (Y[cc] == g[:, None])
    return np.where(cnt >= 3, (gir & use).sum(1) / np.maximum(cnt, 1), np.nan)


def operar(k, ev, g, Y, U, D) -> np.ndarray:
    """Neto (log) entrando taker al open i+1 en la dirección del giro; salida a la barrera o close i+60; misma vela = pérdida."""
    o, c = k["o"], k["c"]
    ent = o[ev + 1]
    win = np.where(g > 0, U[ev], D[ev])
    los = np.where(g > 0, D[ev], U[ev])
    y = Y[ev]
    ex = np.where(y == g, win, np.where((y == -g) | (y == 0), los, c[np.minimum(ev + HMAX, len(c) - 1)]))
    return g * np.log(ex / ent) - COSTO_RT


def evaluar(k, sigs, Y, U, D, valid, s, tp, lim, rng, periodos=None) -> dict:
    t = k["t"]
    a, b = lim
    out = {}
    for tipo in cb.TIPOS:
        sg = sigs[tipo]
        todas = np.flatnonzero(sg)
        ev = todas[(todas >= a) & (todas < b) & valid[todas] & (todas + 1 < len(sg))]
        g = sg[ev].astype(int)
        y = Y[ev]
        res = (y == 1) | (y == -1)
        gir = np.where(res, (y == g).astype(float), np.nan)
        ctl = control(ev, g, todas, Y, s, tp, lim, rng)
        dif = gir - ctl
        W = t[ev] // WEEK_MS
        ok = np.isfinite(dif)
        md, pd_, ic = boot_p(dif, W)
        net = operar(k, ev, g, Y, U, D)
        mn, pn, _ = boot_p(net, W)
        r = {"n": int(ok.sum()), "n_senales": int(len(ev)), "excluidas_pct": round(100 * (1 - res.mean()), 1) if len(ev) else None,
             "giro_pct": round(100 * float(np.nanmean(gir[ok])), 2) if ok.any() else None,
             "control_pct": round(100 * float(np.nanmean(ctl[ok])), 2) if ok.any() else None,
             "dif_pp": round(100 * md, 2) if md == md else None, "ic95_pp": round(100 * ic, 2) if ic == ic else None,
             "p": round(pd_, 5) if pd_ == pd_ else None,
             "neto_pct": round(100 * mn, 4) if mn == mn else None, "p_neto": round(pn, 4) if pn == pn else None,
             "op_ganadoras_pct": round(100 * float((net > 0).mean()), 1) if len(net) else None,
             "techo_pct": round(100 * float((g == cb.TECHO).mean()), 1) if len(g) else None}
        if periodos:
            per = []
            for pa, pb in periodos:
                ia, ib = np.searchsorted(t, pa), np.searchsorted(t, pb)
                sel = ok & (ev >= ia) & (ev < ib)
                per.append(round(100 * float(dif[sel].mean()), 2) if sel.sum() >= 30 else None)
            r["periodos_dif_pp"] = per
            r["periodos_pos"] = sum(1 for x in per if x is not None and x > 0)
        out[tipo] = r
    return out


def preparar(sym: str):
    k = cargar(sym)
    tabla = cargar_tabla()
    sg = sigma15_min(k, tabla, sym)
    s = np.full(len(sg), np.nan)
    s[:-1] = sg[1:]                       # sigma conocida al cierre de i (bloque 5m cerrado antes de abrir i+1)
    sigs = cb.detectar(k, s)
    Y, U, D, valid = resultados(k, s)
    tp = tendencia_previa(k["c"], s)
    return k, sigs, Y, U, D, valid, s, tp


def _lim(k, a_ms, b_ms):
    t = k["t"]
    return int(np.searchsorted(t, a_ms)), int(np.searchsorted(t, b_ms)) - HMAX - 1


def texto(r: dict) -> str:
    return f"tras esta marca el precio giró {round(r['giro_pct'])} de cada 100 veces (al azar: {round(r['control_pct'])})"


def dev() -> dict:
    out = {"fecha": date.today().isoformat(), "k": K, "hmax_min": HMAX, "alpha": ALPHA_DEV, "simbolos": {}}
    for sym in ("BTCUSDT", "ETHUSDT"):
        k, sigs, Y, U, D, valid, s, tp = preparar(sym)
        rng = np.random.default_rng(7)
        out["simbolos"][sym] = evaluar(k, sigs, Y, U, D, valid, s, tp, _lim(k, PERIODOS[0][0], HOLDOUT), rng, PERIODOS)
    B, E = out["simbolos"]["BTCUSDT"], out["simbolos"]["ETHUSDT"]
    pasan = [t for t in cb.TIPOS if (B[t]["dif_pp"] or 0) > 0 and (B[t]["p"] or 1) < ALPHA_DEV and B[t].get("periodos_pos", 0) >= 4
             and (E[t]["dif_pp"] or 0) > 0 and (E[t]["p"] or 1) < 0.05]
    out["pasan_dev"] = pasan
    OUT_DEV.parent.mkdir(exist_ok=True)
    OUT_DEV.write_text(json.dumps(out, indent=1))
    if not pasan:      # veredicto negativo: solo la confluencia como marca visual, con su cifra de desarrollo
        r = B["conf"]
        escribir_validado([], {"conf": {"ventaja": False, "fuente": "desarrollo BTC 2022-01..2026-05",
                                        "texto": "marca visual, sin ventaja comprobada: en pruebas, " + texto(r), **_cifras(r)}})
    return out


def _cifras(r):
    return {k: r.get(k) for k in ("n", "giro_pct", "control_pct", "dif_pp", "p", "neto_pct")}


def escribir_validado(mostrar, etiquetas):
    cb.VALIDADO.write_text(json.dumps({"fuente": "docs/research/cambio.md", "fecha": date.today().isoformat(),
                                       "holdout_desde": "2026-06-01", "mostrar": mostrar, "etiquetas": etiquetas}, indent=1,
                                      ensure_ascii=False))


def final(tipos: list[str]) -> dict:
    devj = json.loads(OUT_DEV.read_text())
    tipos = [t for t in tipos if t in devj.get("pasan_dev", [])]
    if not tipos:
        print("Ninguna prueba pasó desarrollo: el holdout no se abre.")
        return {}
    m = len(tipos)
    out = {"fecha": date.today().isoformat(), "tipos": tipos, "alpha": 0.05 / m, "simbolos": {}}
    for sym in ("BTCUSDT", "ETHUSDT"):
        k, sigs, Y, U, D, valid, s, tp = preparar(sym)
        out["simbolos"][sym] = evaluar(k, sigs, Y, U, D, valid, s, tp, _lim(k, HOLDOUT, FIN), np.random.default_rng(8))
    B, E = out["simbolos"]["BTCUSDT"], out["simbolos"]["ETHUSDT"]
    ok = [t for t in tipos if B[t]["n"] >= 100 and (B[t]["dif_pp"] or 0) > 0 and (B[t]["p"] or 1) < 0.05 / m and (E[t]["dif_pp"] or 0) > 0]
    out["pasan_holdout"] = ok
    OUT_FINAL.write_text(json.dumps(out, indent=1))
    if ok:
        escribir_validado(ok, {t: {"ventaja": True, "fuente": "holdout BTC 2026-06..11", "texto": texto(B[t]), **_cifras(B[t])} for t in ok})
    else:              # pasó desarrollo pero no el holdout: mismo respaldo que el veredicto negativo
        r = devj["simbolos"]["BTCUSDT"]["conf"]
        escribir_validado([], {"conf": {"ventaja": False, "fuente": "desarrollo BTC 2022-01..2026-05",
                                        "texto": "marca visual, sin ventaja comprobada: en pruebas, " + texto(r), **_cifras(r)}})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("fase", choices=("dev", "final"))
    ap.add_argument("--tipos", nargs="*", default=[])
    a = ap.parse_args(argv)
    res = dev() if a.fase == "dev" else final(a.tipos)
    for sym, d in (res.get("simbolos") or {}).items():
        for t, r in d.items():
            print(sym, t, {x: r.get(x) for x in ("n", "giro_pct", "control_pct", "dif_pp", "p", "periodos_pos", "neto_pct",
                                                 "op_ganadoras_pct", "excluidas_pct")})
    print("pasan:", res.get("pasan_dev", res.get("pasan_holdout")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
