"""Diagnóstico de los excesos de borde de v8 frente a objetos Mapillary (docs/research/excesos-borde.md).

Reconstruye los tramos-lado con exceso (semiancho del motor − distancia al objeto > 3 m, mismo criterio que
`mapillary_features.py`) y calcula rasgos físicos independientes de Mapillary sobre la franja entre el objeto y el borde del
motor: categorías v8, causas de incierto, huellas, expansión 2010→2025, bocacalle y filas de objetos. Escribe
docs/evaluacion/excesos_borde.csv (rasgos; la clase se asigna en `clasifica_excesos.py`). No ajusta ningún umbral del motor.
Uso: PLATINUS_DATA_DIR=... nice python scripts/excesos_borde.py [--motor v8] [--solo X] [--salida ruta.csv]
"""

# ruff: noqa: E501
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon, shape
from shapely.ops import unary_union
from shapely.strtree import STRtree

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import mapillary_features as mf  # noqa: E402
import mds_refutacion as mds  # noqa: E402

from platinus import config, corridor  # noqa: E402

EXCESO_M = 3.0
RES = config.DATA_DIR / "resultados"


def a_utm(g):
    return shapely.transform(g, lambda c: np.column_stack(mds.A_UTM.transform(c[:, 0], c[:, 1])))


def zonas(carpeta: str):
    f = RES / carpeta / "zona_expansion.geojson"
    if not f.exists():
        return None
    return unary_union([a_utm(shape(x["geometry"])) for x in json.loads(f.read_text())["features"]])


def categorias(v: dict) -> dict:
    gc = v.get("geometrias_categorias") or {}
    out = {k: (a_utm(shape(gc[k])) if gc.get(k) else None) for k in ("medido", "inferido", "estimado", "excluido")}
    inc = (gc.get("incierto") or {}).get("features") or []
    out["inc"] = [(a_utm(shape(f["geometry"])), f["properties"].get("causa", "?")) for f in inc if f.get("geometry")]
    return out


def franja(p, u, n, signo, s0, s1, a):
    h = a / 2
    return Polygon([p + t * u + signo * s * n for t, s in ((-h, s0), (h, s0), (h, s1), (-h, s1))])


def area_frac(g, fr) -> float:
    return 0.0 if g is None or g.is_empty else float(g.intersection(fr).area / fr.area)


def tramos(lineas):
    """Rinde (línea, dc, ancho, p, u, n) con el mismo muestreo que mapillary_features.main."""
    for ln in lineas:
        for k in range(int(np.ceil(ln.length / mf.TRAMO_M))):
            d0, d1 = k * mf.TRAMO_M, min((k + 1) * mf.TRAMO_M, ln.length)
            dc = (d0 + d1) / 2
            pt = ln.interpolate(dc)
            q0, q1 = ln.interpolate(max(0, dc - 5)), ln.interpolate(min(ln.length, dc + 5))
            u = np.array([q1.x - q0.x, q1.y - q0.y])
            if np.hypot(*u) < 1e-6:
                continue
            u /= np.hypot(*u)
            yield dc, d1 - d0, np.array([pt.x, pt.y]), u, np.array([-u[1], u[0]])


def rasgos(v, nombre, lineas, obj, z1, z2, geos, arbol, pol, cruces_xy):
    cats = categorias(v)
    inc_geo = [g for g, _ in cats["inc"]]
    inc_arb = STRtree(inc_geo) if inc_geo else None
    for dc, aa, p, u, nn in tramos(lineas):
        sb = mds.semis_motor(pol, p, nn)
        if sb is None:
            continue
        tp = mf.topes(obj, p, u, aa)
        for lado, i in (("izq", 0), ("der", 1)):
            tope = tp["prim"][i]
            if sb[i] <= 0 or tope is None or sb[i] - tope <= EXCESO_M:
                continue
            signo = 1 if i == 0 else -1
            dx, dy = obj[:, 0] - p[0], obj[:, 1] - p[1]
            t, s = dx * u[0] + dy * u[1], dx * nn[0] + dy * nn[1]
            dentro = (np.abs(t) <= aa / 2) & (obj[:, 2] == 0)
            lat_mis = np.sort((signo * s)[dentro & (signo * s >= 3) & (signo * s <= 30)])
            lat_op = np.sort((-signo * s)[dentro & (-signo * s >= 3) & (-signo * s <= 30)])
            cerc = int(np.argmin(np.where(dentro & (signo * s >= 3), signo * s, 1e9)))
            fr = franja(p, u, nn, signo, tope + 0.5, sb[i], aa)
            fr_ext = franja(p, u, nn, signo, sb[i], sb[i] + 6, aa)
            ec = shapely.Point(p + signo * sb[i] * nn)
            f = {c: area_frac(cats[c], fr) for c in ("medido", "inferido", "estimado", "excluido")}
            causas: dict = {}
            if inc_arb is not None:
                for j in inc_arb.query(fr, predicate="intersects"):
                    ar = inc_geo[j].intersection(fr).area / fr.area
                    causas[cats["inc"][j][1]] = causas.get(cats["inc"][j][1], 0) + ar
            d_huella = min((geos[j].distance(ec) for j in arbol.query(ec.buffer(15))), default=99.0)
            hh = len(arbol.query(fr_ext, predicate="intersects"))
            cr = min((float(np.hypot(cx - p[0], cy - p[1])) for cx, cy in cruces_xy), default=999.0)
            d_op = float(lat_op.min()) if len(lat_op) else 0.0
            f_centro = excl_centro = 0.0
            if d_op:  # franja entre la fila de objetos de este lado y la del opuesto (posible camellón)
                fc = franja(p, u, nn, signo, -d_op + 0.5, tope - 0.5, aa)
                f_centro, excl_centro = area_frac(pol, fc), area_frac(cats["excluido"], fc)
            ext = lat_mis[(lat_mis >= tope + 3) & (lat_mis <= sb[i] + 3)]
            yield {
                "via": nombre, "d_m": round(dc), "lado": lado, "semi_v8": round(sb[i], 2), "tope_m": round(tope, 2),
                "exceso_m": round(sb[i] - tope, 2), "ancho_m": round(sb[0] + sb[1], 2), "semi_otro_lado": round(sb[1 - i], 2),
                "n_obj_lado": len(lat_mis), "n_obj_opuesto": len(lat_op), "n_fila_externa": len(ext),
                "dist_fila_ext_m": round(float(ext.min()), 2) if len(ext) else "",
                "min_obj_opuesto_m": round(float(lat_op.min()), 2) if len(lat_op) else "",
                "f_medido": round(f["medido"], 2), "f_inferido": round(f["inferido"], 2), "f_estimado": round(f["estimado"], 2),
                "f_excluido": round(f["excluido"], 2), "f_incierto": round(min(1.0, sum(causas.values())), 2),
                "causa_incierto": max(causas, key=causas.get) if causas else "",
                "d_huella_borde_m": round(d_huella, 1), "huellas_franja_ext": hh, "cruce_dist_m": round(cr), "f_centro_motor": round(f_centro, 2), "f_centro_excluido": round(excl_centro, 2),
                "exp_2010_2017": int(z2 is not None and z2.intersects(fr)), "exp_2017_2025": int(z1 is not None and z1.intersects(fr)),
                "cx": round(p[0], 1), "cy": round(p[1], 1), "ux": round(u[0], 4), "uy": round(u[1], 4),
                "ox": round(obj[cerc, 0], 1), "oy": round(obj[cerc, 1], 1),
            }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--motor", default="v8")
    ap.add_argument("--solo", nargs="*")
    ap.add_argument("--salida", default=str(RAIZ / "docs" / "evaluacion" / "excesos_borde.csv"))
    a = ap.parse_args()
    z1, z2 = zonas("reciente_ciudad"), zonas("reciente_ciudad_2010_2017")
    arbol = mds.huellas_utm((4e5, 3e6, 6e5, 3.4e6))
    geos = list(arbol.geometries)
    filas, estado = [], {}
    for pb in sorted((RES / a.motor).glob("*.json")):
        meta = pb.with_suffix(".meta")
        nombre = json.loads(meta.read_text()).get("nombre", pb.stem) if meta.exists() else pb.stem
        if a.solo and nombre not in a.solo:
            continue
        corr = None
        for _ in range(4):  # el índice OSM falla a veces de forma transitoria
            try:
                corr = corridor.identificar(nombre)
                break
            except Exception as exc:  # noqa: BLE001
                print("reintento corredor", nombre, str(exc)[:60], flush=True)
        if corr is None:
            continue
        v = json.loads(pb.read_text())["vialidades"][0]
        lineas = [LineString(w.xy) for w in corr.vias if len(w.xy) >= 2]
        n0 = len(filas)
        cxy = [c.xy for c in corr.cruces]
        try:
            obj = mf.objetos_via(lineas, estado)
        except RuntimeError as exc:  # celda sin caché y sin token: no se descarga
            print("sin caché Mapillary", nombre, str(exc)[:40], flush=True)
            continue
        filas += rasgos(v, nombre, lineas, obj, z1, z2, geos, arbol, mds.poligono_motor(v), cxy)
        print(f"{nombre[:30]:30s} casos={len(filas) - n0}", flush=True)
    with Path(a.salida).open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    print("total", len(filas))


if __name__ == "__main__":
    main()
