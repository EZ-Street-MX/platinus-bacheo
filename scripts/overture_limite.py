# ruff: noqa: E501
"""Prueba prefijada docs/research/overture-limite.md: m² medido+inferido v8 dentro de huellas Overture (+1.0 m).

Uso: nice -n 19 python -m scripts.overture_limite [--v8 DIR] [--salida CSV]
Overture: S3 anónimo (pyarrow). Cachea en .cache/overture_buildings.parquet. No promueve nada a medido.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import pyarrow.dataset as ds
import pyarrow.fs as pafs
import pyarrow.parquet as pq
import shapely
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform, unary_union
from shapely.strtree import STRtree

from platinus import limite_mds

MARGEN_M = limite_mds.MARGEN_M
A_UTM = Transformer.from_crs(4326, 32612, always_xy=True).transform
A_LL = Transformer.from_crs(32612, 4326, always_xy=True).transform
S3 = "overturemaps-us-west-2/release/{rel}/theme=buildings/type=building/"
RAIZ = Path(__file__).resolve().parents[1]


def cargar_via(ruta: Path):
    d = json.loads(ruta.read_text())
    gc = d["vialidades"][0]["geometrias_categorias"]
    gs = [transform(A_UTM, shape(gc[k])) for k in ("medido", "inferido") if gc.get(k)]
    return unary_union(gs) if gs else shapely.Polygon()


def descargar(bbox, release, cache: Path):
    if cache.exists():
        return pq.read_table(cache)
    fs = pafs.S3FileSystem(anonymous=True, region="us-west-2")
    dset = ds.dataset(S3.format(rel=release), filesystem=fs, format="parquet")
    f = ((ds.field("bbox", "xmin") <= bbox[2]) & (ds.field("bbox", "xmax") >= bbox[0])
         & (ds.field("bbox", "ymin") <= bbox[3]) & (ds.field("bbox", "ymax") >= bbox[1]))
    t = dset.to_table(columns=["id", "geometry", "sources"], filter=f)
    cache.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(t, cache)
    return t


def clasificar(tabla, previas):
    """(todas_utm, nuevas_utm, fuentes): nueva = no intersecta ninguna huella previa (OSM/MS del motor)."""
    geos = [transform(A_UTM, g) for g in shapely.from_wkb(tabla["geometry"].to_pylist())]
    arbol = STRtree(previas) if previas else None
    nuevas = [g for g in geos if arbol is None or not any(previas[i].intersects(g) for i in arbol.query(g))]
    fuentes: dict = {}
    for s in tabla["sources"].to_pylist():
        k = (s[0] or {}).get("dataset", "?") if s else "?"
        fuentes[k] = fuentes.get(k, 0) + 1
    return geos, nuevas, fuentes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--v8", default=str(RAIZ / "data/resultados/v8"))
    ap.add_argument("--salida", default=str(RAIZ / "docs/evaluacion/overture_limite_v8.csv"))
    ap.add_argument("--release", default="2026-11-18.0")
    a = ap.parse_args()
    vias = {p.stem: cargar_via(p) for p in sorted(Path(a.v8).glob("*.json"))}
    caja = unary_union(list(vias.values())).bounds
    x0, y0 = A_LL(caja[0] - 50, caja[1] - 50)
    x1, y1 = A_LL(caja[2] + 50, caja[3] + 50)
    tabla = descargar((x0, y0, x1, y1), a.release, RAIZ / ".cache/overture_buildings.parquet")
    res = limite_mds.huellas_utm(caja)
    previas = res[1] if res else []
    geos, nuevas, fuentes = clasificar(tabla, previas)
    zp = unary_union([g.buffer(MARGEN_M) for g in previas]) if previas else shapely.Polygon()
    zn = unary_union([g.buffer(MARGEN_M) for g in nuevas]) if nuevas else shapely.Polygon()
    zo = unary_union([g.buffer(MARGEN_M) for g in geos])
    filas = []
    for v, g in vias.items():
        filas.append({"via": v, "medido_inferido_m2": round(g.area, 1),
                      "en_previas_m2": round(g.intersection(zp).area, 1),
                      "en_overture_m2": round(g.intersection(zo).area, 1),
                      "en_nuevas_m2": round(g.intersection(zn).difference(zp).area, 1)})
    tot = {k: round(sum(f[k] for f in filas), 1) for k in filas[0] if k != "via"}
    filas.append({"via": "TOTAL", **tot})
    with open(a.salida, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    pct = 100 * tot["en_nuevas_m2"] / tot["medido_inferido_m2"]
    print(f"release={a.release} overture={len(geos)} previas={len(previas)} nuevas={len(nuevas)} fuentes={fuentes}")
    print(f"total={tot}  nuevas/medido+inferido={pct:.3f}%")


if __name__ == "__main__":
    main()
