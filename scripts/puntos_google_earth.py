# ruff: noqa: E501
"""Puntos de calibración de ancho para medir A MANO con la regla de Google Earth Pro (docs/research/google-earth-reevaluacion.md).

Muestreo aleatorio estratificado por clase de ancho v8 (<12, 12–15, ≥15 m) sobre las 51 vías; partición AJUSTE/PRUEBA
por vía congelada ANTES de recibir mediciones. El ancho v8 va en el CSV de evaluación, NO en el KML ni en la hoja de
captura (para no sesgar a quien mide).
Uso: python scripts/puntos_google_earth.py [--n 10] [--semilla 20261204]
Salidas: docs/evaluacion/ge_puntos.csv (con ancho v8), ge_captura.csv (hoja en blanco), ge_puntos.kml.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import LineString, Point, shape
from shapely.ops import unary_union

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from platinus import config, corridor  # noqa: E402

A_UTM = Transformer.from_crs(4326, 32612, always_xy=True)
A_GEO = Transformer.from_crs(32612, 4326, always_xy=True)
PASO_M, BORDE_M, TRANSECTO_M = 40.0, 60.0, 70.0
CLASES = [("<12", 0, 12), ("12-15", 12, 15), (">=15", 15, 99)]


def poligono(v: dict):
    gs = [shapely.transform(shape(g), lambda c: np.column_stack(A_UTM.transform(c[:, 0], c[:, 1])))
          for k in ("medido", "inferido") if (g := (v.get("geometrias_categorias") or {}).get(k))]
    return unary_union(gs) if gs else None


def ancho(pol, ln: LineString, d: float) -> float | None:
    """Ancho v8 en el transecto perpendicular al eje OSM; solo la pieza que contiene el punto (una calzada)."""
    p, q = ln.interpolate(d), ln.interpolate(min(d + 2, ln.length))
    u = np.array([q.x - p.x, q.y - p.y])
    if not np.linalg.norm(u):
        return None
    n = np.array([-u[1], u[0]]) / np.linalg.norm(u)
    t = LineString([(p.x - n[0] * TRANSECTO_M, p.y - n[1] * TRANSECTO_M), (p.x + n[0] * TRANSECTO_M, p.y + n[1] * TRANSECTO_M)])
    x = t.intersection(pol)
    piezas = [g for g in getattr(x, "geoms", [x]) if g.length > 0]
    cerca = [g for g in piezas if g.distance(p) < 1.0]
    return round(cerca[0].length, 1) if cerca else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10, help="puntos por clase")
    ap.add_argument("--semilla", type=int, default=20261204)
    a = ap.parse_args()
    rnd = random.Random(a.semilla)
    res = config.DATA_DIR / "resultados" / "v8"
    cands = []
    for pj in sorted(res.glob("*.json")):
        meta = pj.with_suffix(".meta")
        if not meta.exists():
            continue
        nombre = json.loads(meta.read_text()).get("nombre", pj.stem)
        pol = poligono(json.loads(pj.read_text())["vialidades"][0])
        try:
            corr = corridor.identificar(nombre)
        except Exception as exc:  # noqa: BLE001
            print("sin corredor", nombre, str(exc)[:50])
            continue
        if pol is None:
            continue
        for ln in (LineString(v.xy) for v in corr.vias if len(v.xy) >= 2):
            for d in np.arange(BORDE_M, ln.length - BORDE_M, PASO_M):
                w = ancho(pol, ln, float(d))
                if w and 3 <= w <= 40:
                    p = ln.interpolate(float(d))
                    cands.append({"via": nombre, "x": p.x, "y": p.y, "ancho_v8_m": w})
    vias = sorted({c["via"] for c in cands})
    rnd.shuffle(vias)
    part = {v: ("AJUSTE" if i % 2 == 0 else "PRUEBA") for i, v in enumerate(vias)}
    sel = []
    for et, lo, hi in CLASES:
        pool = [c for c in cands if lo <= c["ancho_v8_m"] < hi]
        rnd.shuffle(pool)
        usadas: dict[str, int] = {}
        for c in pool:  # máx. 2 por vía y ≥300 m entre puntos
            if len([s for s in sel if s["clase"] == et]) >= a.n:
                break
            if usadas.get(c["via"], 0) >= 2 or any(Point(c["x"], c["y"]).distance(Point(s["x"], s["y"])) < 300 for s in sel):
                continue
            usadas[c["via"]] = usadas.get(c["via"], 0) + 1
            sel.append({**c, "clase": et})
    ev = RAIZ / "docs" / "evaluacion"
    filas = []
    for i, s in enumerate(sel, 1):
        lon, lat = A_GEO.transform(s["x"], s["y"])
        filas.append({"id": f"GE{i:02d}", "via": s["via"], "lat": round(lat, 6), "lon": round(lon, 6),
                      "clase_v8": s["clase"], "particion": part[s["via"]], "ancho_v8_m": s["ancho_v8_m"]})
    campos = ["id", "via", "lat", "lon", "clase_v8", "particion", "ancho_v8_m"]
    with (ev / "ge_puntos.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(filas)
    with (ev / "ge_captura.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "via", "lat", "lon", "ancho_medido_m", "fecha_imagen", "dudoso_si_no", "nota"])
        w.writerows([[r["id"], r["via"], r["lat"], r["lon"], "", "", "", ""] for r in filas])
    pm = "\n".join(f"<Placemark><name>{r['id']}</name><description>{r['via']}</description>"
                   f"<Point><coordinates>{r['lon']},{r['lat']},0</coordinates></Point></Placemark>" for r in filas)
    (ev / "ge_puntos.kml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2">'
                                      f"<Document><name>PLATINUS puntos de ancho</name>\n{pm}\n</Document></kml>\n",
                                      encoding="utf-8")
    cuenta = {et: sum(r["clase_v8"] == et for r in filas) for et, _, _ in CLASES}
    print(f"{len(cands)} candidatos, {len(vias)} vías; {len(filas)} puntos {cuenta}")


if __name__ == "__main__":
    main()
