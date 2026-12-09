"""Backtest de la REGLA COMPLETA del asistente (`advisor.Advisor`) con velas de 1 minuto, sin información futura.

Qué se reproduce
- Cada cierre de vela de 5 m (T múltiplo de 5 min) se generan las señales de "5m" (velas 1m), "15m" (velas 5m) y "1h"
  (velas 15m) igual que el motor en vivo: `build_signal(h, compute(últimas `window` velas), [], None, {})`, con micro
  vacío (el libro/OI/liquidaciones históricos no son gratuitos) y usando SOLO velas completamente cerradas en T
  (vela de tf con apertura t0 cerrada si t0 + tf <= T). "1m" recibe una copia de la señal de 5m (el asistente no la pondera).
- Un `Advisor` real (Store temporal, fuente "backtest") decide entradas y salidas por tiempo / cambio de señales.

Ejecución (decisión metodológica; propuesta para DECISIONS.md #22)
- El asistente decide en T con el cierre de la última vela de 1 m; el LLENADO real es la APERTURA de la vela siguiente.
- Las entradas solo se evalúan en los pasos de 5 m. Con posición abierta se gestiona CADA vela de 1 m:
  se recorre la vela con el camino pesimista y se le pasa al Advisor el precio que dispara el evento, de modo que su
  estado interno (stop a entrada en objetivo 1, enfriamiento, motivo de salida) es exactamente el suyo:
    1) extremo adverso (mínimo si largo) toca el stop vigente  -> update(T, stop)   => "stop"
       (si la vela ABRE más allá del stop, se llena a la apertura: hueco en contra).
    2) si no, extremo favorable toca objetivo 2               -> update(T, tp2)    => "objetivo 2"
    3) si no, toca objetivo 1 (stop aún sin mover)            -> update(T, tp1)    => stop pasa a entrada;
       si en la MISMA vela el extremo adverso toca la entrada  -> update(T, entrada) => "stop" (orden desconocido => peor caso).
    4) si no hubo evento                                       -> update(T, cierre) => puede salir por "tiempo" o
       "señales cambiaron"; esas salidas se llenan a la apertura de la vela siguiente.
  Regla conservadora: si una vela toca stop y objetivo, cuenta el stop.
- Costo: 2 × (fee_bps + slippage_bps) de Settings por operación (ida y vuelta), igual que `Advisor._close`.
- Una operación aún abierta al final de los datos se descarta (no se conoce su resultado).

Estadística
- El asistente tiene parámetros FIJOS (no se ajustan con estos datos) => todas las operaciones se reportan como
  "fuera_de_muestra". Limitación: no se puede verificar que los parámetros no se eligieron mirando el histórico.
- Línea base aleatoria: mismas entradas, mismas salidas (hora y precio), dirección aleatoria (inversión de signo,
  `n_perm` permutaciones). p-valor de permutación = (k + 1) / (n_perm + 1), nunca 0.
- Estabilidad: estadísticas por bloques temporales consecutivos (la regla no se re-entrena; sirve para ver si la
  ventaja, si existe, es constante o depende de un periodo).
"""
from __future__ import annotations

import math
import os
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from .. import prefs as pf
from ..advisor import Advisor
from ..bars import Bar, bars_to_arrays, resample
from ..config import Settings
from ..features import compute
from ..signals import HORIZON_TF, build_signal
from ..storage import Store
from .evaluate import wilson

STEP_MS = 300_000           # (estilos rápida/normal) señales y entradas en cada cierre de vela de 5 m
M1 = 60_000
HZ = ("5m", "15m", "1h")    # horizontes que pondera el asistente (estilo normal)
# Por estilo: horizontes que se calculan y paso de decisión. Larga decide en cierres de 1 h; los stops/objetivos se
# simulan siempre vela a vela de 1 m.
STYLE_BT = {"scalp": {"hz": ("5m", "15m"), "step": 300_000}, "intradia": {"hz": HZ, "step": 300_000},
            "swing": {"hz": ("1h", "4h", "1d"), "step": 3_600_000}}
DROP = ("explanation", "calibrated")   # campos de la señal que el asistente no usa (ahorra memoria)


@dataclass
class Trade:
    side: int
    t_signal: int        # T de la decisión (cierre de la vela de 1 m)
    t_in: int            # hora del llenado de entrada (apertura de la vela siguiente)
    t_out: int           # hora del llenado de salida
    entry: float         # precio de llenado de entrada
    exit: float          # precio de llenado de salida
    why: str
    gross: float         # retorno bruto (fracción)
    net: float           # retorno neto de comisiones y deslizamiento


# ---------------- señales (puras: solo dependen de velas cerradas) ----------------
def _slim(sig: dict) -> dict:
    return {k: v for k, v in sig.items() if k not in DROP}


def _sig_chunk(args) -> list[dict]:
    """Calcula las señales de un horizonte para una lista de k (= nº de velas cerradas). Ejecutable en otro proceso."""
    h, arr, off, ks, window = args
    out = []
    for k in ks:
        lo = max(0, k - window)
        if k - lo < 40:
            out.append(_slim(build_signal(h, None, [], None, {})))
            continue
        sub = {key: v[lo - off:k - off] for key, v in arr.items()}
        out.append(_slim(build_signal(h, compute(sub), [], None, {})))
    return out


def _signals_for(h: str, arr: dict, ks: np.ndarray, window: int, workers: int) -> dict[int, dict]:
    uniq = np.unique(ks)
    if workers <= 1 or len(uniq) < 2000:
        return dict(zip(uniq.tolist(), _sig_chunk((h, arr, 0, uniq.tolist(), window))))
    size = max(500, len(uniq) // (workers * 4))
    jobs = []
    for s in range(0, len(uniq), size):
        part = uniq[s:s + size].tolist()
        lo = max(0, part[0] - window)
        jobs.append((h, {key: v[lo:part[-1]] for key, v in arr.items()}, lo, part, window))
    out: dict[int, dict] = {}
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for job, res in zip(jobs, ex.map(_sig_chunk, jobs)):
            out.update(zip(job[3], res))
    return out


# ---------------- simulación ----------------
def prepare(bars: list[Bar], estilo: str, window: int = 600, workers: int | None = None) -> dict:
    """Señales por paso de decisión del estilo (no dependen de la frecuencia: se reutilizan en el barrido)."""
    cfgb = STYLE_BT[estilo]
    step_ms = cfgb["step"]
    workers = workers if workers is not None else max(1, min(4, (os.cpu_count() or 1)))
    a = bars_to_arrays(bars)
    close_t = a["t"] + M1
    steps = np.where(close_t // step_ms != a["t"] // step_ms)[0]   # velas que cierran en (o cruzan) un múltiplo del paso
    t0 = time.time()
    sig_maps: dict[str, tuple[np.ndarray, dict[int, dict]]] = {}
    for h in cfgb["hz"]:
        tf = HORIZON_TF[h]
        arr = a if tf == M1 else bars_to_arrays(resample(bars, tf))
        ks = np.searchsorted(arr["t"], close_t[steps] - tf, side="right")   # nº de velas de tf cerradas en T
        sig_maps[h] = (ks, _signals_for(h, arr, ks, window, workers))
    return {"a": a, "close_t": close_t, "steps": steps, "sig_maps": sig_maps, "hz": cfgb["hz"], "segundos": time.time() - t0}


def simulate(bars: list[Bar], cfg: Settings | None = None, window: int = 600, workers: int | None = None,
             signals_fn: Callable[[int], dict] | None = None, estilo: str | None = None, frecuencia: str | None = None,
             prep: dict | None = None) -> tuple[list[Trade], dict]:
    """Recorre las velas de 1 m y devuelve (operaciones cerradas, metadatos).
    `signals_fn(T) -> sigs` sustituye a las señales calculadas (solo para pruebas de la lógica de ejecución).
    `estilo`/`frecuencia`: preferencias del asistente (por defecto las predeterminadas de prefs.DEFAULT)."""
    cfg = cfg or Settings()
    prefs = pf.validate({"estilo": estilo or pf.DEFAULT["estilo"], "frecuencia": frecuencia or pf.DEFAULT["frecuencia"]})
    cost = 2 * (cfg.fee_bps + cfg.slippage_bps) / 1e4
    a = bars_to_arrays(bars) if prep is None else prep["a"]
    t, o, hi, lo, c = (a[k] for k in ("t", "o", "h", "l", "c"))
    N = len(bars)
    close_t = t + M1
    t0 = time.time()
    if signals_fn is None:
        prep = prep or prepare(bars, prefs["estilo"], window, workers)
        steps, sig_maps, hzs = prep["steps"], prep["sig_maps"], prep["hz"]
        t_sig = prep["segundos"]
    else:
        step_ms = STYLE_BT[prefs["estilo"]]["step"]
        steps = np.where(close_t // step_ms != t // step_ms)[0]
        t_sig = 0.0

    def sigs_at(si: int) -> dict:
        if signals_fn is not None:
            return signals_fn(int(close_t[steps[si]]))
        s = {h: sig_maps[h][1][int(sig_maps[h][0][si])] for h in hzs}
        if "5m" in s:
            s["1m"] = {**s["5m"], "horizon": "1m"}
        return s

    trades: list[Trade] = []
    with tempfile.TemporaryDirectory() as td:
        store = Store(Path(td) / "assistant_bt.sqlite", "backtest")
        adv = Advisor(cfg, store, prefs=prefs)
        cur: dict | None = None       # operación abierta: {side, t_signal, j_in, entry}
        sigs: dict | None = None
        step_of = {int(j): si for si, j in enumerate(steps)}

        def why_of(pid: int) -> str:
            return store.db.execute("SELECT why_exit FROM advice WHERE id=?", (pid,)).fetchone()[0]

        def close_trade(px: float, t_out: int, why: str) -> None:
            nonlocal cur
            g = (px / cur["entry"] - 1) * cur["side"]
            trades.append(Trade(cur["side"], cur["t_signal"], int(t[cur["j_in"]]), t_out, cur["entry"], px, why, g, g - cost))
            cur = None

        for j in range(N):
            T = int(close_t[j])
            si = step_of.get(j)
            if si is not None:
                sigs = sigs_at(si)
            if sigs is None:
                continue
            if cur is not None and j >= cur["j_in"]:
                p = adv.pos
                pid, side = p["id"], p["side"]
                adverse, fav = (lo[j], hi[j]) if side > 0 else (hi[j], lo[j])
                level, gap_ok = None, False
                if (adverse - p["stop"]) * side <= 0:                       # 1) stop (gana sobre objetivo)
                    level, gap_ok = p["stop"], True
                    adv.update(T, level, sigs, True, "")
                elif (fav - p["tp2"]) * side >= 0:                          # 2) objetivo 2
                    level, gap_ok = p["tp2"], True
                    adv.update(T, level, sigs, True, "")
                elif not p["be"] and (fav - p["tp1"]) * side >= 0:          # 3) objetivo 1 -> stop a entrada
                    adv.update(T, p["tp1"], sigs, True, "")
                    if adv.pos is not None and (adverse - adv.pos["stop"]) * side <= 0:
                        level = adv.pos["stop"]
                        adv.update(T, level, sigs, True, "")
                else:                                                       # 4) sin evento de precio
                    adv.update(T, float(c[j]), sigs, True, "")
                if adv.pos is None:
                    why = why_of(pid)
                    if why in ("stop", "objetivo 2") and level is not None:
                        gap = (o[j] - level) * side    # la vela abrió más allá del nivel => se llena a la apertura
                        px = float(o[j]) if gap_ok and ((why == "stop" and gap <= 0) or (why == "objetivo 2" and gap >= 0)) else float(level)
                        close_trade(px, T, why)
                    elif j + 1 < N:                                         # tiempo / señales: apertura siguiente
                        close_trade(float(o[j + 1]), int(t[j + 1]), why)
                    else:
                        close_trade(float(c[j]), T, why)
                continue
            if cur is None and adv.pos is None and si is not None:
                r = adv.update(T, float(c[j]), sigs, True, "")
                if adv.pos is not None and r.get("state") == "nueva":
                    if j + 1 >= N:
                        break                                               # sin vela siguiente: no se puede llenar
                    cur = {"side": adv.pos["side"], "t_signal": T, "j_in": j + 1, "entry": float(o[j + 1])}
        store.db.close()

    meta = {"estilo": prefs["estilo"], "frecuencia": prefs["frecuencia"], "velas_1m": N, "pasos_decision": int(len(steps)),
            "paso_min": STYLE_BT[prefs["estilo"]]["step"] // 60_000, "inicio": int(t[0]) if N else None,
            "fin": int(close_t[-1]) if N else None, "abierta_al_final_descartada": cur is not None,
            "segundos_senales": round(t_sig, 1), "segundos_total": round(time.time() - t0 + t_sig, 1),
            "costo_ida_y_vuelta_bps": round(cost * 1e4, 3), "precio_inicio": float(c[0]) if N else None,
            "precio_fin": float(c[-1]) if N else None}
    return trades, meta


# ---------------- estadística ----------------
def trade_stats(net: np.ndarray, gross: np.ndarray) -> dict:
    """Mismas claves que evaluate.stats (sin precision_mov_fuerte, que exige horizonte fijo)."""
    n = len(net)
    if n == 0:
        return {"n": 0}
    eq = np.cumsum(net)
    dd = float(np.min(eq - np.maximum.accumulate(np.concatenate(([0.0], eq)))[1:]))
    hit = int(np.sum(gross > 0))
    a, b = wilson(hit, n)
    mu = float(np.mean(net))
    s = float(np.std(net, ddof=1)) if n > 1 else 0.0
    return {"n": n, "acierto_dir": round(hit / n, 4), "ic95": [round(a, 4), round(b, 4)],
            "acierto_neto": round(float(np.mean(net > 0)), 4), "neto_medio_bps": round(mu * 1e4, 3),
            "neto_total_pct": round(float(eq[-1]) * 100, 3), "max_dd_pct": round(dd * 100, 3),
            "t_stat": round(mu / (s / math.sqrt(n)), 3) if s > 0 else None}


def compare(tr: list[Trade], cost: float, meta: dict, n_perm: int = 2000, seed: int = 12345) -> dict:
    if not tr:
        return {}
    g = np.array([x.gross for x in tr])
    d = np.array([x.side for x in tr])
    mu = float(np.mean(g - cost))
    rng = np.random.default_rng(seed)
    flips = rng.choice((-1, 1), size=(n_perm, len(g)))
    rnd = (flips * (g * d)[None, :]).mean(axis=1) - cost      # g·d = movimiento del precio a favor del largo
    k = int(np.sum(rnd >= mu))
    longg = g * d
    return {"p_valor_vs_aleatorio": round((k + 1) / (n_perm + 1), 4), "permutaciones": n_perm,
            "aleatorio_neto_medio_bps": round(float(np.mean(rnd)) * 1e4, 3),
            "aleatorio_p95_neto_medio_bps": round(float(np.percentile(rnd, 95)) * 1e4, 3),
            "siempre_largo_neto_medio_bps": round(float(np.mean(longg - cost)) * 1e4, 3),
            "buy_hold_pct": round((meta["precio_fin"] / meta["precio_inicio"] - 1) * 100, 3),
            "nota": "Aleatorio = mismas entradas y salidas (hora y precio), dirección al azar."}


def report(trades: list[Trade], meta: dict, n_blocks: int = 6, n_perm: int = 2000) -> dict:
    cost = meta["costo_ida_y_vuelta_bps"] / 1e4
    net = np.array([x.net for x in trades])
    gross = np.array([x.gross for x in trades])
    span = max(1, (meta["fin"] or 0) - (meta["inicio"] or 0))
    in_mkt = sum(x.t_out - x.t_in for x in trades)
    motivos: dict[str, int] = {}
    for x in trades:
        motivos[x.why] = motivos.get(x.why, 0) + 1
    edges = np.linspace(meta["inicio"], meta["fin"], n_blocks + 1)
    bloques = []
    for b in range(n_blocks):
        sel = [x for x in trades if edges[b] <= x.t_signal < edges[b + 1] or (b == n_blocks - 1 and x.t_signal == edges[-1])]
        st = trade_stats(np.array([x.net for x in sel]), np.array([x.gross for x in sel]))
        st.update({"bloque": b + 1, "inicio": int(edges[b]), "fin": int(edges[b + 1]),
                   "pct_tiempo_en_mercado": round(100 * sum(x.t_out - x.t_in for x in sel) / max(1, edges[b + 1] - edges[b]), 2)})
        bloques.append(st)
    pos_blocks = sum(1 for b in bloques if b.get("n", 0) and b["neto_medio_bps"] > 0)
    dur = [(x.t_out - x.t_in) / 60_000 for x in trades]
    return {
        "fuera_de_muestra": trade_stats(net, gross),
        "comparacion": compare(trades, cost, meta, n_perm=n_perm),
        "bloques": bloques,
        "bloques_con_neto_positivo": f"{pos_blocks}/{n_blocks}",
        "resumen": {"recomendaciones": len(trades), "largos": sum(1 for x in trades if x.side > 0),
                    "cortos": sum(1 for x in trades if x.side < 0),
                    "pct_tiempo_en_mercado": round(100 * in_mkt / span, 2),
                    "duracion_media_min": round(float(np.mean(dur)), 1) if dur else None,
                    "motivos_salida": motivos},
        "metodo": ("Regla completa del Advisor; señales en cada cierre de 5 m solo con velas cerradas; entrada a la apertura "
                   "de la vela de 1 m siguiente; stop/objetivos vela a vela de 1 m (stop y objetivo en la misma vela => stop); "
                   "salidas por tiempo/señales a la apertura siguiente; micro (libro/OI/liquidaciones) vacío; parámetros fijos."),
        **meta,
    }


def run(bars: list[Bar], cfg: Settings | None = None, window: int = 600, workers: int | None = None,
        n_blocks: int = 6, n_perm: int = 2000, estilo: str | None = None, frecuencia: str | None = None,
        prep: dict | None = None) -> dict:
    trades, meta = simulate(bars, cfg, window=window, workers=workers, estilo=estilo, frecuencia=frecuencia, prep=prep)
    return report(trades, meta, n_blocks=n_blocks, n_perm=n_perm)


def sweep(bars: list[Bar], cfg: Settings | None = None, window: int = 600, workers: int | None = None,
          n_blocks: int = 6, n_perm: int = 2000, estilos=None, frecuencias=None) -> dict[str, dict]:
    """Las combinaciones estilo x frecuencia. Las señales se calculan una vez por estilo. Clave: "estilo/frecuencia"."""
    out: dict[str, dict] = {}
    for e in estilos or list(pf.STYLES):
        prep = prepare(bars, e, window, workers)
        for f in frecuencias or list(pf.FREQS):
            out[f"{e}/{f}"] = run(bars, cfg, window, workers, n_blocks, n_perm, estilo=e, frecuencia=f, prep=prep)
    return out
