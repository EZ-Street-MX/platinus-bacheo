"""Línea de tendencia / canal dominante sobre velas CERRADAS (5m por defecto; 1m opcional con tf_ms=60_000).

GUÍA VISUAL. No es predicción: la tendencia como señal direccional ya se probó sin alfa (docs/research/tendencia.md,
niveles.md, direccion_eventos.md). Propiedades medidas (toque, reacción, ruptura, duración) en docs/research/trendlines.md
(`btcintel/research/trendlines_bt.py`); solo lo que pasó la validación se muestra con cifra (btcintel/validated/trendlines.json).

Método (fijo, sin ajuste a resultados):
- Pivotes: swing high/low = máximo/mínimo estricto a la izquierda y >= a la derecha en ±k velas; confirmado k velas después.
- Candidatas: pares de pivotes del mismo tipo (mínimos -> soporte, máximos -> resistencia) entre los últimos `max_piv`,
  separados >= `min_sep` velas, dentro de `ventana` velas. Recta en log-precio.
- Toque: pivote del mismo tipo a <= tol·sigma15 de la recta (incluye las 2 anclas). Violación: cierre del lado contrario
  a > tolv·sigma15. Puntaje = sum(peso recencia de toques) - lam·sum(peso de violaciones), peso = exp(-edad/tau).
- Válida: >= 3 toques, <= max_viol violaciones, no rota en la última vela, pendiente y distancia acotadas (en sigma15).
- Canal: paralela por el extremo opuesto (máximo de highs sobre un soporte / mínimo de lows bajo una resistencia).
- Histéresis (TrendTracker): solo recalcula al cierre de vela; reemplaza la línea solo si (1) se rompe con cierre más allá de
  brk·sigma15, (2) aparece otra con >= toques+2 y puntaje >= 1.25x, o (3) lleva `caduca` velas sin toque o quedó a más de
  max_dist·sigma15 del precio, y hay otra válida.
sigma15 = sigma log a 15 min de `primer_paso.sigma_horizonte` (HAR); sin ella, aproximación realizada (marcada).
Función pura + clase con estado; solo numpy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

TF_MS = 300_000


@dataclass(frozen=True)
class Params:
    k: int = 3                 # velas a cada lado para confirmar un pivote
    ventana: int = 288         # velas de búsqueda (24 h en 5m)
    max_piv: int = 12          # últimos pivotes por tipo para formar pares
    min_sep: int = 6           # separación mínima entre anclas (velas)
    tol: float = 0.15          # toque: |pivote - recta| <= tol·sigma15
    tolv: float = 0.15         # violación: cierre del lado contrario > tolv·sigma15
    brk: float = 0.5           # ruptura: cierre del lado contrario > brk·sigma15
    tau: float = 96.0          # recencia (velas)
    lam: float = 1.0           # penalización por violación
    max_viol: int = 2
    min_toques: int = 3
    max_pend: float = 2.0      # |pendiente| <= max_pend·sigma15 por hora
    max_dist: float = 6.0      # |precio - recta| <= max_dist·sigma15
    lateral: float = 0.5       # |pendiente| < lateral·sigma15 por hora -> "lateral"
    mas_toques: int = 2        # reemplazo por rival: toques >= actuales + mas_toques ...
    mas_puntaje: float = 1.25  # ... y puntaje >= mas_puntaje x actual
    caduca: int = 144          # velas sin toque para aceptar otra válida (12 h en 5m)
    vida_rota: int = 36        # velas que se sigue mostrando una línea rota sin reemplazo


P0 = Params()


def pivotes(h: np.ndarray, l: np.ndarray, k: int = 3) -> tuple[np.ndarray, np.ndarray]:
    """Índices de swing highs y swing lows confirmados (requieren k velas cerradas a cada lado)."""
    h = np.asarray(h, float)
    l = np.asarray(l, float)
    n = len(h)
    if n < 2 * k + 1:
        e = np.zeros(0, int)
        return e, e
    from numpy.lib.stride_tricks import sliding_window_view as sw
    wh, wl = sw(h, 2 * k + 1), sw(l, 2 * k + 1)
    ch, cl = h[k:n - k], l[k:n - k]
    ih = (ch > wh[:, :k].max(1)) & (ch >= wh[:, k + 1:].max(1))
    il = (cl < wl[:, :k].min(1)) & (cl <= wl[:, k + 1:].min(1))
    base = np.arange(k, n - k)
    return base[ih], base[il]


def sigma_aprox(c: np.ndarray, tf_ms: int = TF_MS, n: int = 288) -> float | None:
    """Respaldo si no hay HAR: desviación de retornos log de las últimas n velas, escalada a 15 min. Marcada como aproximada."""
    c = np.asarray(c, float)[-(n + 1):]
    if len(c) < 30:
        return None
    s = float(np.std(np.diff(np.log(c))))
    return s * math.sqrt(900_000 / tf_ms) if s > 0 else None


def _prep(t, h, l, c, p: Params, tf_ms: int) -> dict:
    S = min(len(c), p.ventana + 2 * p.k)
    t = np.asarray(t, np.int64)[-S:]
    h, l, c = (np.asarray(a, float)[-S:] for a in (h, l, c))
    ih, il = pivotes(h, l, p.k)
    return {"t": t, "x": t / tf_ms, "Lh": np.log(h), "Ll": np.log(l), "Lc": np.log(c), "ih": ih, "il": il, "S": S}


def _buscar(d: dict, sig: float, p: Params, tf_ms: int) -> dict | None:
    """Mejor candidata (soporte o resistencia) sobre el contexto preparado."""
    x, Lc, S = d["x"], d["Lc"], d["S"]
    bph = 3_600_000 / tf_ms
    idx = np.arange(S)
    w = np.exp(-(S - 1 - idx) / p.tau)
    best = None
    for kind, s, P, Y in (("soporte", 1.0, d["il"], d["Ll"]), ("resistencia", -1.0, d["ih"], d["Lh"])):
        P = P[-p.max_piv:]
        if len(P) < p.min_toques:
            continue
        ii, jj = np.triu_indices(len(P), 1)
        a, b = P[ii], P[jj]
        m = (x[b] - x[a]) >= p.min_sep
        if not m.any():
            continue
        a, b = a[m], b[m]
        sl = (Y[b] - Y[a]) / (x[b] - x[a])
        y1 = Y[a]
        Vp = y1[:, None] + sl[:, None] * (x[P][None, :] - x[a][:, None])
        touch = (P[None, :] >= a[:, None]) & (np.abs(Y[P][None, :] - Vp) <= p.tol * sig)
        Vc = y1[:, None] + sl[:, None] * (x[None, :] - x[a][:, None])
        lado = s * (Lc[None, :] - Vc)                       # > 0: lado correcto
        viol = (idx[None, :] > a[:, None]) & (lado < -p.tolv * sig)
        nt, nv = touch.sum(1), viol.sum(1)
        score = (touch * w[P][None, :]).sum(1) - p.lam * (viol * w[None, :]).sum(1)
        ok = ((nt >= p.min_toques) & (nv <= p.max_viol) & (lado[:, -1] >= -p.brk * sig)
              & (np.abs(sl) * bph <= p.max_pend * sig) & (np.abs(lado[:, -1]) <= p.max_dist * sig))
        if not ok.any():
            continue
        cand = np.flatnonzero(ok)
        j = cand[np.lexsort((-b[cand], -nt[cand], -score[cand]))[0]]   # puntaje, luego toques, luego ancla más reciente
        if best is None or score[j] > best["score"]:
            best = {"kind": kind, "s": s, "x1": float(x[a[j]]), "y1": float(y1[j]), "slope": float(sl[j]),
                    "x2": float(x[b[j]]), "score": float(score[j]), "toques": int(nt[j]), "viol": int(nv[j]),
                    "touch_t": set(int(v) for v in d["t"][P[touch[j]]]),
                    "viol_t": set(int(v) for v in d["t"][viol[j]])}
    if best is not None:
        best["off"] = _offset(d, best)
    return best


def _offset(d: dict, L: dict, prev: float = 0.0) -> float:
    """Desplazamiento (log) de la paralela del canal: extremo opuesto desde el ancla."""
    m = d["x"] >= L["x1"]
    if not m.any():
        return prev
    V = L["y1"] + L["slope"] * (d["x"][m] - L["x1"])
    if L["s"] > 0:
        return max(prev, float((d["Lh"][m] - V).max()))
    return min(prev, float((d["Ll"][m] - V).min()))


def linea_dominante(t, h, l, c, sigma15: float, tf_ms: int = TF_MS, p: Params = P0) -> dict | None:
    """Función pura: mejor línea (sin histéresis) con velas CERRADAS. Devuelve el dict de salida o None."""
    if sigma15 is None or not sigma15 > 0 or len(c) < 2 * p.k + 3:
        return None
    d = _prep(t, h, l, c, p, tf_ms)
    L = _buscar(d, float(sigma15), p, tf_ms)
    if L is None:
        return None
    L.update(roto=False, creado_ms=int(d["t"][-1]), id=1, last_touch_t=max(L["touch_t"]))
    return salida(L, int(d["t"][-1]), float(sigma15), float(d["Lc"][-1]), tf_ms, p)


def valor(L: dict, t_ms: int, tf_ms: int = TF_MS) -> float:
    """Log-precio de la recta en t_ms."""
    return L["y1"] + L["slope"] * (t_ms / tf_ms - L["x1"])


def salida(L: dict, t_last: int, sig: float, lc_last: float, tf_ms: int = TF_MS, p: Params = P0, extra: dict | None = None) -> dict:
    bph = 3_600_000 / tf_ms
    t1 = int(round(L["x1"] * tf_ms))
    v1, v2 = valor(L, t1, tf_ms), valor(L, t_last, tf_ms)
    tipo = "lateral" if abs(L["slope"]) * bph < p.lateral * sig else ("alcista" if L["slope"] > 0 else "bajista")
    pt = lambda tt, v: {"t": int(tt), "precio": round(math.exp(v), 2)}   # noqa: E731
    canal = None
    off = L.get("off", 0.0)
    if abs(off) > p.tol * sig:
        par = {"p1": pt(t1, v1 + off), "p2": pt(t_last, v2 + off)}
        prin = {"p1": pt(t1, v1), "p2": pt(t_last, v2)}
        canal = {"sup": par, "inf": prin} if off > 0 else {"sup": prin, "inf": par}
    out = {"tipo": tipo, "lado": L["kind"], "p1": pt(t1, v1), "p2": pt(t_last, v2),
           "pendiente_pct_h": round((math.exp(L["slope"] * bph) - 1) * 100, 4), "toques": int(L["toques"]),
           "violaciones": int(L.get("viol", 0)), "ultima_violacion": max(L["viol_t"]) if L.get("viol_t") else None,
           "ultimo_toque": L.get("last_touch_t"), "canal": canal, "roto": bool(L.get("roto")),
           "creado_ms": int(L["creado_ms"]), "id": int(L.get("id", 0)), "t_calc": int(t_last),
           "distancia_sigma": round(L["s"] * (lc_last - v2) / sig, 2), "sigma15": round(sig, 6)}
    if extra:
        out.update(extra)
    return out


@dataclass
class TrendTracker:
    """Línea estable con histéresis. update() con velas CERRADAS; solo recalcula si llegó una vela nueva."""
    tf_ms: int = TF_MS
    p: Params = P0
    cur: dict | None = None
    out: dict | None = None
    cambios: list = field(default_factory=list)     # t de cada reemplazo (no cuenta la primera creación)
    _last: int = -1
    _last_piv: int = -1
    _next_id: int = 1

    def _score(self, L: dict, t_last: int) -> float:
        f = lambda tt: math.exp(-(t_last - tt) / (self.p.tau * self.tf_ms))   # noqa: E731
        return sum(f(tt) for tt in L["touch_t"]) - self.p.lam * sum(f(tt) for tt in L["viol_t"])

    def _mismo(self, a: dict, b: dict, t_last: int, sig: float) -> bool:
        tol = self.p.tol * sig
        return (a["kind"] == b["kind"] and abs(valor(a, t_last, self.tf_ms) - valor(b, t_last, self.tf_ms)) <= tol
                and abs(valor(a, int(b["x1"] * self.tf_ms), self.tf_ms) - b["y1"]) <= tol)

    def update(self, t, h, l, c, sigma15: float | None) -> dict | None:
        if len(t) == 0 or int(t[-1]) == self._last:
            return self.out
        p, tf = self.p, self.tf_ms
        self._last = t_last = int(t[-1])
        fuente = "har"
        if sigma15 is None or not sigma15 > 0:
            sigma15, fuente = sigma_aprox(c, tf), "aprox"
        if sigma15 is None or len(c) < 2 * p.k + 3:
            return self.out
        sig = float(sigma15)
        d = _prep(t, h, l, c, p, tf)
        piv = np.concatenate([d["ih"], d["il"]])
        last_piv = int(d["t"][piv].max()) if len(piv) else -1
        nuevo_piv = last_piv > self._last_piv
        self._last_piv = max(self._last_piv, last_piv)
        L = self.cur
        if L is not None:                                       # actualiza toques/violaciones/canal/ruptura de la actual
            P, Y = (d["il"], d["Ll"]) if L["s"] > 0 else (d["ih"], d["Lh"])
            tp = d["t"][P]
            m = (tp >= L["x1"] * tf) & (np.abs(Y[P] - (L["y1"] + L["slope"] * (d["x"][P] - L["x1"]))) <= p.tol * sig)
            L["touch_t"].update(int(v) for v in tp[m])
            V = L["y1"] + L["slope"] * (d["x"] - L["x1"])
            lado = L["s"] * (d["Lc"] - V)
            L["viol_t"].update(int(v) for v in d["t"][(d["t"] > L["x1"] * tf) & (lado < -p.tolv * sig)])
            L["toques"], L["viol"] = len(L["touch_t"]), len(L["viol_t"])
            L["last_touch_t"] = max(L["touch_t"])
            L["off"] = _offset(d, L, L.get("off", 0.0))
            if not L["roto"] and lado[-1] < -p.brk * sig:
                L["roto"], L["roto_t"] = True, t_last
        stale = L is not None and not L["roto"] and ((t_last - L["last_touch_t"]) >= p.caduca * tf
                                                     or abs(lado[-1]) > p.max_dist * sig)
        cand = _buscar(d, sig, p, tf) if (L is None or L["roto"] or nuevo_piv or stale) else None
        if cand is not None and L is not None and self._mismo(cand, L, t_last, sig):
            cand = None
        nuevo = False
        if cand is not None:
            if L is None or L["roto"] or stale:
                nuevo = True
            elif cand["toques"] >= L["toques"] + p.mas_toques and cand["score"] >= p.mas_puntaje * max(self._score(L, t_last), 1e-9):
                nuevo = True
        if nuevo:
            if L is not None:
                self.cambios.append(t_last)
            cand.update(roto=False, creado_ms=t_last, id=self._next_id, last_touch_t=max(cand["touch_t"]))
            self._next_id += 1
            self.cur = L = cand
        elif L is not None and L["roto"] and t_last - L["roto_t"] >= p.vida_rota * tf:
            self.cambios.append(t_last)
            self.cur = L = None
        self.out = None if L is None else salida(L, t_last, sig, float(d["Lc"][-1]), tf, p, {"sigma_fuente": fuente})
        return self.out


def estadistica(path=None) -> dict:
    """Texto llano para la UI desde btcintel/validated/trendlines.json: solo propiedades que pasaron dev Y holdout llevan cifra."""
    import json
    from pathlib import Path
    f = Path(path) if path else Path(__file__).parent / "validated" / "trendlines.json"
    try:
        v = json.loads(f.read_text())
    except (OSError, ValueError):
        return {"validada": False, "texto": "guía visual, sin ventaja comprobada", "items": []}
    items = [{"propiedad": k, "texto": x.get("texto"), "n": x.get("n"), "ic95": x.get("ic95")}
             for k, x in (v.get("validadas") or {}).items()]
    d = v.get("descriptivo") or {}
    txt = "; ".join(i["texto"] for i in items if i["texto"]) or v.get("nota") or "guía visual, sin ventaja comprobada"
    dur = (f"Duración típica medida: {d['duracion_mediana_h']:g} h (mediana; mitad central {d['duracion_p25_h']:g}-"
           f"{d['duracion_p75_h']:g} h, n={d['n_lineas']}). Descriptivo, no es ventaja.") if "duracion_mediana_h" in d else None
    return {"validada": bool(items), "texto": txt, "items": items, "duracion": dur, "fuente": v.get("fuente")}
