"""m² que v10x pasa de incierto (v8) a inferido, por detalle de la causa v8, y mayores trozos.
Uso: python scripts/detalle_continuidad.py [motor=v10x]"""

import collections
import glob
import json
import os
import sys

import shapely
from pyproj import Transformer
from shapely.geometry import shape

motor = sys.argv[1] if len(sys.argv) > 1 else "v10x"
base = os.environ.get("PLATINUS_DATA_DIR", "data") + "/resultados/"
f2u = Transformer.from_crs(4326, 32612, always_xy=True)


def utm(g):
    return shapely.transform(g, lambda c: np.column_stack(f2u.transform(c[:, 0], c[:, 1])))


import numpy as np  # noqa: E402

por_detalle = collections.Counter()
grandes = []
for f in sorted(glob.glob(f"{base}{motor}/*.json")):
    slug = os.path.basename(f)[:-5]
    a = json.load(open(f"{base}v8/{slug}.json"))["vialidades"][0]["geometrias_categorias"]
    b = json.load(open(f))["vialidades"][0]["geometrias_categorias"]
    ga, gb = (utm(shape(x)) for x in (a["inferido"], b["inferido"]))
    nuevo = gb.difference(ga.buffer(0.05))
    if nuevo.is_empty:
        continue
    for ft in a["incierto"]["features"]:
        p = ft["properties"]
        if p.get("causa") != "fallo_algoritmo":
            continue
        g = utm(shape(ft["geometry"]))
        por_detalle[p["detalle"]] += g.intersection(nuevo).area
    for p in shapely.get_parts(nuevo):
        if p.area > 100:
            cx, cy = f2u.transform(p.centroid.x, p.centroid.y, direction="INVERSE")
            grandes.append((p.area, slug, cx, cy))
for k, v in por_detalle.most_common():
    print(f"{v:8.0f} m2  {k}")
print(f"{sum(por_detalle.values()):8.0f} m2  total")
for g in sorted(grandes, reverse=True)[:6]:
    print(f"{g[0]:6.0f} m2 {g[1]} lon={g[2]:.5f} lat={g[3]:.5f}")
