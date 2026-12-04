"""Presupuesto TEÓRICO de error de superficie por vía (no es un error medido).

Por vía, con los resultados reales (`$PLATINUS_DATA_DIR/resultados/nuevo/<slug>.json`):
  A = medido + inferido (m², totales del motor). P = perímetro EXTERIOR de medido ∪ inferido ∪ incierto
  (EPSG:32612, simplificado 0.5 m para quitar escalones); los bordes medido|incierto los cubre el incierto.
  Error de borde con desplazamiento normal σ_b (m):
    - correlado: σ_A = P·σ_b            (todo el borde se desplaza igual: sesgo sistemático, cota superior)
    - tramos:    σ_A = σ_b·sqrt(P·L)    (independiente entre tramos de borde de L = 40 m, tramo del motor)
    - cuantización GSD g: σ_q = sqrt(P·g³/12) (borde uniforme ±g/2 por píxel, independiente; despreciable)
  Incierto: intervalo [A, A + incierto] (sin supuesto de distribución).
  IC95 combinado: [A − 1.96·σ_A, A + incierto + 1.96·σ_A]. σ_b = 3.0 m viene de OAM n=1 (distancia media de
  bordes, no firmada, mismo método, otra fecha): orientativo. Alternativas 0.5 / 1 / 2 m.

Uso: PLATINUS_DATA_DIR=<repo>/data python -m scripts.presupuesto_error [--csv salida.csv]
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import statistics
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import unary_union

SIGMAS_B_M = (0.5, 1.0, 2.0, 3.0)
L_TRAMO_M = 40.0
GSD_M = 1.0
Z95 = 1.96
SIMPLIFICA_M = 0.5
_UTM = Transformer.from_crs("EPSG:4326", "EPSG:32612", always_xy=True)
CSV_DEF = Path(__file__).resolve().parents[1] / "docs" / "evaluacion" / "presupuesto_error.csv"
NOTA = "presupuesto teorico (no es error medido)"


def sigma_borde(perimetro_m: float, sigma_b_m: float, modelo: str, l_tramo_m: float = L_TRAMO_M) -> float:
    """σ_A (m²) por desplazamiento normal de borde σ_b."""
    if modelo == "correlado":
        return perimetro_m * sigma_b_m
    if modelo == "tramos":
        return sigma_b_m * math.sqrt(perimetro_m * min(l_tramo_m, perimetro_m))
    raise ValueError(modelo)


def sigma_cuantizacion(perimetro_m: float, gsd_m: float = GSD_M) -> float:
    """σ_A (m²) por posición de borde uniforme ±g/2 en cada píxel de borde, independiente."""
    return math.sqrt(perimetro_m * gsd_m**3 / 12.0)


def intervalo(area_m2: float, incierto_m2: float, sigma_a_m2: float, z: float = Z95) -> tuple[float, float]:
    return max(0.0, area_m2 - z * sigma_a_m2), area_m2 + incierto_m2 + z * sigma_a_m2


def _geom(g) -> object | None:
    if not g:
        return None
    if g.get("type") == "FeatureCollection":
        gs = [shape(f["geometry"]) for f in g.get("features", []) if f.get("geometry")]
        return unary_union(gs) if gs else None
    return shape(g)


def _utm_xy(c):
    x, y = _UTM.transform(c[:, 0], c[:, 1])
    return np.column_stack([x, y])


def perimetro_utm(geoms_4326: list) -> float:
    gs = [shapely.transform(g, _utm_xy) for g in geoms_4326 if g is not None and not g.is_empty]
    if not gs:
        return 0.0
    u = unary_union([g.buffer(0) for g in gs])
    return float(u.simplify(SIMPLIFICA_M, preserve_topology=True).length)


def presupuesto_via(v: dict, slug: str = "", parametros=None) -> list[dict]:
    """Filas (una por σ_b × modelo) para una vialidad del JSON de resultados."""
    cat = v.get("m2_por_categoria") or {}
    med, inf, inc = (float(cat.get(k) or 0.0) for k in ("medido", "inferido", "incierto"))
    gc = v.get("geometrias_categorias") or {}
    p = perimetro_utm([_geom(gc.get(k)) for k in ("medido", "inferido", "incierto")])
    a = med + inf
    sq = sigma_cuantizacion(p)
    base = {
        "via": slug or v.get("nombre_consultado", ""),
        "area_medido_inferido_m2": round(a, 1),
        "incierto_m2": round(inc, 1),
        "perimetro_m": round(p, 1),
        "sigma_cuantizacion_m2": round(sq, 1),
        "clase_ancho": "",
        "ell_m": "",
        "ic95_inferior_m2": "",
        "ic95_superior_m2": "",
    }
    filas = []
    for sb in SIGMAS_B_M:
        for modelo in ("correlado", "tramos"):
            s = math.hypot(sigma_borde(p, sb, modelo), sq)
            lo, hi = intervalo(a, inc, s)
            c = (lo + hi) / 2
            filas.append(
                base
                | {
                    "sigma_b_m": sb,
                    "modelo": modelo,
                    "sigma_area_m2": round(s, 1),
                    "ic95_inf_m2": round(lo, 1),
                    "ic95_sup_m2": round(hi, 1),
                    "semiancho_rel_pct": round(100 * (hi - lo) / 2 / c, 1) if c > 0 else "",
                    "nota": NOTA,
                }
            )
    if parametros:
        clase, ell, sb = parametros
        sigma = sb * math.sqrt(2 * ell * p)
        lo, hi = intervalo(a, 0, sigma)
        filas.append(base | {
            "clase_ancho": clase, "ell_m": ell, "sigma_b_m": sb, "modelo": "variograma",
            "sigma_area_m2": round(sigma, 1),
            "ic95_inferior_m2": round(lo, 1), "ic95_superior_m2": round(hi, 1),
            "ic95_inf_m2": "", "ic95_sup_m2": "", "semiancho_rel_pct": "",
            "nota": "IC95 teórico de borde sobre medido+inferido; sin validación independiente",
        })
    return filas


def resumen(filas: list[dict]) -> dict:
    """Mediana del semiancho relativo del IC por (σ_b, modelo)."""
    g: dict = {}
    for f in filas:
        if f["semiancho_rel_pct"] != "":
            g.setdefault((f["sigma_b_m"], f["modelo"]), []).append(f["semiancho_rel_pct"])
    return {k: round(statistics.median(v), 1) for k, v in sorted(g.items())}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    datos = Path(os.environ.get("PLATINUS_DATA_DIR", "data"))
    ap.add_argument("--dir", type=Path, default=datos / "resultados" / "nuevo")
    ap.add_argument("--csv", type=Path, default=CSV_DEF)
    from scripts.variograma_borde import FUSIONADOS, SALIDA, clase_ancho

    ap.add_argument("--variograma", type=Path, default=SALIDA)
    ap.add_argument("--anchos", type=Path, default=FUSIONADOS, help="CSV con anchos Mapillary por tramo")
    a = ap.parse_args(argv)
    variograma, anchos = {}, {}
    if a.variograma.is_file():
        with a.variograma.open(encoding="utf-8") as archivo:
            variograma = {
                r["clase_ancho"]: (r["clase_ancho"], float(r["ell_m"]), float(r["sigma_b_m"]))
                for r in csv.DictReader(archivo) if r["ell_m"] and r["sigma_b_m"]
            }
    if variograma and a.anchos.is_file():
        with a.anchos.open(encoding="utf-8") as archivo:
            for r in csv.DictReader(archivo):
                ancho = float(r.get("B") or r.get("B_2023_m") or "nan")
                if math.isfinite(ancho) and ancho > 0 and not r.get("excluido"):
                    anchos.setdefault(r["via"], []).append(ancho)
    filas = []
    for ruta in sorted(a.dir.glob("*.json")):
        d = json.loads(ruta.read_text())
        for v in d.get("vialidades", []):
            if v.get("encontrada"):
                valores = anchos.get(ruta.stem)
                parametros = variograma.get(clase_ancho(statistics.median(valores))) if valores else None
                filas += presupuesto_via(v, ruta.stem, parametros)
    if not filas:
        print("sin resultados en", a.dir)
        return 1
    a.csv.parent.mkdir(parents=True, exist_ok=True)
    with a.csv.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    print(f"{len(filas)} filas -> {a.csv} ({NOTA})")
    for (sb, m), med in resumen(filas).items():
        print(f"sigma_b={sb} m {m:9s}: mediana semiancho IC95 = {med} %")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
