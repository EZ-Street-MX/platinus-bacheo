"""Total de las 51 vías (unión sin doble conteo) de v8 vs un motor con continuidad, y rango.

Uso: python scripts/total_continuidad.py v10x   (medido+inferido e incierto por unión geométrica UTM)"""

import glob
import json
import os
import sys

from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform, unary_union

motor = sys.argv[1] if len(sys.argv) > 1 else "v10x"
base = os.environ.get("PLATINUS_DATA_DIR", "data") + "/resultados/"
tr = Transformer.from_crs(4326, 32612, always_xy=True).transform


def cat(v, k):
    g = v["geometrias_categorias"].get(k)
    if not g:
        return None
    if "features" in g:
        gs = [shape(f["geometry"]) for f in g["features"]]
        gs = [x for x in gs if not x.is_empty]
        return transform(tr, unary_union(gs)) if gs else None
    return transform(tr, shape(g))


def total(m, slugs):
    med, inc = [], []
    for s in slugs:
        v = json.load(open(f"{base}{m}/{s}.json"))["vialidades"][0]
        for k in ("medido", "inferido"):
            g = cat(v, k)
            if g is not None:
                med.append(g.buffer(0))
        g = cat(v, "incierto")
        if g is not None:
            inc.append(g.buffer(0))
    um = unary_union(med)
    ui = unary_union(inc).difference(um)
    return um.area, ui.area


slugs = sorted(os.path.basename(f)[:-5] for f in glob.glob(f"{base}{motor}/*.json"))
for m in ("v8", motor):
    a, b = total(m, slugs)
    print(f"{m}: {len(slugs)} vias, medido+inferido (union) {a:,.0f} m2, incierto {b:,.0f} m2")
