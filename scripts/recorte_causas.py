"""Recorte QA (800 px) de una causa de incierto sobre la ortofoto (incierto amarillo, medido rojo).

Uso: python scripts/recorte_causas.py resultado.json "<detalle>" salida.png [--rank 0]  (rank: n-ésimo mayor trozo)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import shapely
from PIL import Image, ImageDraw
from pyproj import Transformer
from rasterio.transform import from_origin
from shapely.geometry import shape

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from platinus import ciudad, raster  # noqa: E402

COL = {"incierto": (255, 255, 0), "medido": (255, 0, 0), "inferido": (0, 255, 255)}


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("json")
    p.add_argument("detalle")
    p.add_argument("salida")
    p.add_argument("--rank", type=int, default=0)
    p.add_argument("--medio", type=float, default=60.0, help="semilado de la ventana (m)")
    a = p.parse_args(argv)
    v = json.load(open(a.json))["vialidades"][0]
    t = Transformer.from_crs(4326, 32612, always_xy=True).transform
    utm = lambda g: shapely.transform(shape(g), lambda c: np.column_stack(t(c[:, 0], c[:, 1])))  # noqa: E731
    todos = v["geometrias_categorias"]["incierto"]["features"]
    fs = [f for f in todos if f["properties"]["detalle"].startswith(a.detalle)]
    fs.sort(key=lambda f: -f["properties"]["area_m2"])
    c = utm(fs[a.rank]["geometry"]).centroid
    w, s, e, n = c.x - a.medio, c.y - a.medio, c.x + a.medio, c.y + a.medio
    img = max(ciudad.imagenes(), key=lambda i: shapely.from_wkb(i["huella"]).contains(c) * 1 - i["gsd_m"])
    g = img["gsd_m"]
    nx = ny = int(2 * a.medio / g)
    rgb, _ = raster.leer_grilla_utm(Path(img["ruta"]), from_origin(w, n, g, g), nx, ny)
    im = Image.fromarray(np.clip(np.moveaxis(rgb, 0, -1), 0, 255).astype("uint8")).resize((800, 800))
    d = ImageDraw.Draw(im)
    k = 800 / (2 * a.medio)
    caja = shapely.box(w, s, e, n)

    def pintar(geom, col):
        for q in shapely.get_parts(geom.intersection(caja)):
            if q.geom_type == "Polygon":
                d.line([((x - w) * k, (n - y) * k) for x, y in q.exterior.coords], fill=col, width=2)

    for k_ in ("medido", "inferido"):
        gg = (v.get("geometrias_categorias") or {}).get(k_)
        if gg:
            pintar(utm(gg), COL[k_])
    for f in v["geometrias_categorias"]["incierto"]["features"]:
        pintar(utm(f["geometry"]), COL["incierto"])
    im.save(a.salida)
    print(fs[a.rank]["properties"], f"gsd={g:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
