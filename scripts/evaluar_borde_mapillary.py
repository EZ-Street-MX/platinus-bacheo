"""Evalúa el ancho del motor (INEGI 2010) por tramo contra el ancho Mapillary 2023 (referencia independiente de la ortofoto).

Tramos: los de `docs/evaluacion/anchos_fusionados.csv` con ancho Mapillary, sin `excluido` (cruce <25 m o cambio Sentinel-2).
Partición POR VÍA (semilla fija, ~50/50): se calibra solo con `ajuste`; se reporta `evaluacion`. IC95 por bootstrap de vías.
Mapillary 2023 tiene su propio sesgo y las obras 2010-2023 contaminan: es referencia relativa, no verdad de campo.
Uso: python -m scripts.evaluar_borde_mapillary --motor v4 [--csv salida.csv] [--solo-vias a b]"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parent.parent
TABLA = RAIZ / "docs" / "evaluacion" / "anchos_fusionados.csv"
SEMILLA = 20261203
UMBRAL_M = 2.0


def _f(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return math.nan


def tramos_referencia(tabla: Path = TABLA) -> list[dict]:
    """[{via, tramo, B}] con ancho Mapillary y sin exclusión."""
    out = []
    for r in csv.DictReader(tabla.open(encoding="utf-8")):
        b = _f(r["B_2023_m"])
        if math.isfinite(b) and not r["excluido"]:
            out.append({"via": r["via"], "tramo": r["tramo"], "B": b})
    return out


def particion(vias: list[str], semilla: int = SEMILLA) -> dict[str, str]:
    v = sorted(set(vias))
    random.Random(semilla).shuffle(v)
    corte = len(v) // 2
    return {s: ("ajuste" if i < corte else "evaluacion") for i, s in enumerate(v)}


def medir_motor(D: Path, motor: str, tramos: list[dict]) -> list[dict]:
    """Añade A (medido+inferido / longitud, ventana ±30 m) e `inc` (m² inciertos / m² de ventana) del motor."""
    from pyproj import Transformer
    from shapely.geometry import LineString, shape
    from shapely.ops import transform, unary_union

    from platinus import mapa

    t = Transformer.from_crs(4326, 32612, always_xy=True).transform
    geo = {}
    for p in (D / "resultados" / "sentinel2").glob("*.geojson"):
        for x in json.loads(p.read_text())["features"]:
            geo[(p.stem, x["properties"]["tramo"])] = x["geometry"]
    sl = {}
    out = []
    for r in tramos:
        s = r["via"]
        if s not in sl:
            d = json.loads((D / "resultados" / motor / f"{s}.json").read_text(encoding="utf-8"))
            gc = (d.get("vialidades") or [{}])[0].get("geometrias_categorias") or {}

            def uni(cats):
                ps = []
                for c in cats:
                    g = gc.get(c)
                    if g:
                        gs = [x["geometry"] for x in g["features"]] if g.get("type") == "FeatureCollection" else [g]
                        ps += [transform(t, shape(x)) for x in gs if x]
                return unary_union(ps) if ps else None

            sl[s] = (uni(("medido", "inferido")), uni(("incierto",)))
        asf, inc = sl[s]
        g = geo.get((s, r["tramo"]))
        if g is None or asf is None:
            continue
        ln = transform(t, LineString(g["coordinates"]))
        v = mapa._ancho_motor({"geometry": g}, asf, t).get("ancho_motor_2010_m")
        if v is None:
            continue
        ven = ln.buffer(mapa._RADIO_COMPARA_M, cap_style="flat")
        fi = (inc.intersection(ven).area / ven.area) if inc is not None else 0.0
        out.append(r | {"A": float(v), "inc": round(fi, 4), "len": ln.length})
    return out


def estadisticos(err: np.ndarray) -> dict:
    return {
        "n": int(err.size), "sesgo_m": float(np.median(err)) if err.size else math.nan,
        "mae_m": float(np.mean(np.abs(err))) if err.size else math.nan,
        "pct_lt2": float(100 * np.mean(np.abs(err) < UMBRAL_M)) if err.size else math.nan,
    }


def bootstrap_vias(filas: list[dict], n: int = 2000, semilla: int = 0) -> dict:
    vias = sorted({r["via"] for r in filas})
    por = {v: np.array([r["A"] - r["B"] for r in filas if r["via"] == v]) for v in vias}
    rng = np.random.default_rng(semilla)
    res = {"sesgo_m": [], "mae_m": [], "pct_lt2": []}
    for _ in range(n):
        e = np.concatenate([por[vias[i]] for i in rng.integers(0, len(vias), len(vias))])
        s = estadisticos(e)
        for k in res:
            res[k].append(s[k])
    return {k: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] for k, v in res.items()}


def resumen(filas: list[dict], parte: dict[str, str]) -> dict:
    out = {}
    for p in ("ajuste", "evaluacion"):
        f = [r for r in filas if parte[r["via"]] == p]
        e = np.array([r["A"] - r["B"] for r in f])
        out[p] = estadisticos(e) | {"vias": len({r["via"] for r in f}), "ic95": bootstrap_vias(f) if f else {}}
        out[p]["inc_medio"] = float(np.mean([r["inc"] for r in f])) if f else math.nan
    return out


def main() -> None:
    import os

    ap = argparse.ArgumentParser()
    ap.add_argument("--motor", required=True)
    ap.add_argument("--csv")
    ap.add_argument("--json")
    a = ap.parse_args()
    D = Path(os.environ.get("PLATINUS_DATA_DIR", RAIZ / "data"))
    tr = tramos_referencia()
    disp = {p.stem for p in (D / "resultados" / a.motor).glob("*.json")}
    tr = [r for r in tr if r["via"] in disp]
    filas = medir_motor(D, a.motor, tr)
    parte = particion([r["via"] for r in tramos_referencia()])
    res = resumen(filas, parte)
    for p, v in res.items():
        ic = v["ic95"]
        print(p, f"vias={v['vias']} n={v['n']} sesgo={v['sesgo_m']:+.2f} {ic.get('sesgo_m')} MAE={v['mae_m']:.2f} "
              f"{ic.get('mae_m')} %<2m={v['pct_lt2']:.1f} inc={v['inc_medio']:.3f}")
    if a.csv:
        with open(a.csv, "w", newline="") as fh:
            w = csv.DictWriter(fh, ["via", "tramo", "particion", "A", "B", "inc", "len"])
            w.writeheader()
            for r in filas:
                w.writerow({k: r[k] for k in ("via", "tramo", "A", "B", "inc", "len")} | {"particion": parte[r["via"]]})
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
