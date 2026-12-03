# ruff: noqa: E501
"""Auditoría v6 (panel): error motor−Mapillary 2023 por VÍA y por CLASE DE ANCHO, y triple colocación estratificada.

Solo mide, no ajusta umbrales. Clases por ancho Mapillary B: <12 m, 12–15 m, >=15 m. Partición ajuste/evaluación de
`scripts.evaluar_borde_mapillary` (por vía, semilla fija); IC95 = bootstrap de vías. Triple colocación (A motor, B Mapillary,
C Sentinel-2) con las fuentes de `data/resultados/fusion/_fuentes_<motor>.csv`, EXCLUYENDO las vías de ajuste de
docs/research/borde-saturado.md; además sin la fuente C (solo A vs B: no hay σ por pares, se da el sesgo y la diferencia).
Uso: python -m scripts.auditoria_v6 --motores v5 v6 [--salida docs/evaluacion/auditoria_v6.csv]"""
from __future__ import annotations

import argparse
import csv
import math
import os
from pathlib import Path

import numpy as np

from scripts import evaluar_borde_mapillary as ev
from scripts import triple_colocacion as tc

CLASES = (("<12", 0.0, 12.0), ("12-15", 12.0, 15.0), (">=15", 15.0, math.inf))


def clase(b: float) -> str:
    return next(n for n, lo, hi in CLASES if lo <= b < hi)


def ic_vias(e_por_via: dict[str, np.ndarray], n: int = 2000, semilla: int = 0) -> dict:
    vias = sorted(e_por_via)
    rng = np.random.default_rng(semilla)
    res = {"sesgo_m": [], "mae_m": []}
    for _ in range(n):
        e = np.concatenate([e_por_via[vias[i]] for i in rng.integers(0, len(vias), len(vias))])
        res["sesgo_m"].append(np.median(e))
        res["mae_m"].append(np.mean(np.abs(e)))
    return {k: (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))) for k, v in res.items()}


def fila(motor, parte, cl, via, f) -> dict:
    e = np.array([r["A"] - r["B"] for r in f])
    por = {}
    for r in f:
        por.setdefault(r["via"], []).append(r["A"] - r["B"])
    por = {k: np.array(v) for k, v in por.items()}
    ic = ic_vias(por) if len(por) >= 2 else {"sesgo_m": (math.nan,) * 2, "mae_m": (math.nan,) * 2}
    return {
        "motor": motor, "particion": parte, "clase_ancho_m": cl, "via": via, "n_tramos": e.size, "n_vias": len(por),
        "sesgo_m": round(float(np.median(e)), 2), "sesgo_ic95_inf": round(ic["sesgo_m"][0], 2),
        "sesgo_ic95_sup": round(ic["sesgo_m"][1], 2), "mae_m": round(float(np.mean(np.abs(e))), 2),
        "mae_ic95_inf": round(ic["mae_m"][0], 2), "mae_ic95_sup": round(ic["mae_m"][1], 2),
        "pct_lt2m": round(float(100 * np.mean(np.abs(e) < ev.UMBRAL_M)), 1),
        "incierto_medio": round(float(np.mean([r["inc"] for r in f])), 3),
    }


def tabla_motor(motor: str, D: Path) -> list[dict]:
    tr = ev.tramos_referencia()
    disp = {p.stem for p in (D / "resultados" / motor).glob("*.json")}
    filas = ev.medir_motor(D, motor, [r for r in tr if r["via"] in disp])
    parte = ev.particion([r["via"] for r in tr])
    out = []
    for p in ("ajuste", "evaluacion"):
        fp = [r for r in filas if parte[r["via"]] == p]
        for cl in ("todas", *(c[0] for c in CLASES)):
            f = fp if cl == "todas" else [r for r in fp if clase(r["B"]) == cl]
            if f:
                out.append(fila(motor, p, cl, "(todas)", f))
    for v in sorted({r["via"] for r in filas}):
        f = [r for r in filas if r["via"] == v]
        out.append(fila(motor, parte[v], "todas", v, f))
        for cl in (c[0] for c in CLASES):
            g = [r for r in f if clase(r["B"]) == cl]
            if g:
                out.append(fila(motor, parte[v], cl, v, g))
    return out


def triple_estrato(X: np.ndarray, vias: np.ndarray, boot: int = 1000) -> dict:
    if len(X) < 10 or len(set(vias)) < 3:
        return {"n": len(X), "n_vias": len(set(vias))}
    t = tc.triple(X)
    bt = tc.bootstrap_por_via(X, vias, boot)
    se, ss = tc._sig(t["var_estandar"]), tc._sig(t["var_escala"])
    return {
        "n": len(X), "n_vias": len(set(vias)),
        **{f"sigma_{f}_est": round(float(se[i]), 2) for i, f in enumerate("ABC")},
        **{f"sigma_{f}_est_ic": f"[{bt['sig_estandar'][0][i]:.2f};{bt['sig_estandar'][2][i]:.2f}]" for i, f in enumerate("ABC")},
        "sigma_A_escala": round(float(ss[0]), 2), "frac_var_neg_A": round(float(bt["frac_neg_estandar"][0]), 2),
        "sesgo_A_menos_B_m": round(float(np.mean(X[:, 0] - X[:, 1])), 2),
        "mae_A_B_m": round(float(np.mean(np.abs(X[:, 0] - X[:, 1]))), 2),
    }


def triple_motor(motor: str, D: Path) -> list[dict]:
    cache = D / "resultados" / "fusion" / f"_fuentes_{motor}.csv"
    filas = tc._leer(cache)
    parte = ev.particion([r["via"] for r in ev.tramos_referencia()])
    ok, vistos = [], set()
    for r in filas:
        if (r["clase_s2"] == "sin_cambio" and not r["cruce"] and all(np.isfinite(r[k]) for k in "ABC")
                and parte.get(r["via"]) != "ajuste" and r["tramo"] not in vistos):
            vistos.add(r["tramo"])
            ok.append(r)
    out = []
    for cl in ("todas", *(c[0] for c in CLASES)):
        f = ok if cl == "todas" else [r for r in ok if clase(r["B"]) == cl]
        X = np.array([[r[k] for k in "ABC"] for r in f]).reshape(-1, 3)
        v = np.array([r["via"] for r in f])
        # sin C: con solo A y B no hay σ por pares; se reportan sesgo y MAE de A−B (σ_A²+σ_B² = var(A−B))
        d = X[:, 0] - X[:, 1] if len(f) else np.array([])
        out.append({"motor": motor, "clase_ancho_m": cl, "con_C": triple_estrato(X, v)} | {
            "sin_C": {"n": len(f), "var_AmenosB": round(float(np.var(d, ddof=1)), 2) if len(d) > 2 else math.nan,
                      "sd_AmenosB_m": round(float(np.std(d, ddof=1)), 2) if len(d) > 2 else math.nan}})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--motores", nargs="+", default=["v5", "v6"])
    ap.add_argument("--salida", default="docs/evaluacion/auditoria_v6.csv")
    ap.add_argument("--triple", nargs="*", default=[])
    a = ap.parse_args()
    D = Path(os.environ.get("PLATINUS_DATA_DIR", ev.RAIZ / "data"))
    filas = []
    for m in a.motores:
        filas += tabla_motor(m, D)
    for f in filas:
        f["tipo"] = "error_vs_mapillary"
    for m in a.triple:
        for r in triple_motor(m, D):
            filas.append({"tipo": "triple_con_C", "motor": m, "clase_ancho_m": r["clase_ancho_m"], **r["con_C"]})
            filas.append({"tipo": "triple_sin_C", "motor": m, "clase_ancho_m": r["clase_ancho_m"], **r["sin_C"]})
    campos = list(dict.fromkeys(k for f in filas for k in f))
    with open(a.salida, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, campos)
        w.writeheader()
        w.writerows(filas)
    print(len(filas), "filas ->", a.salida)


if __name__ == "__main__":
    main()
