"""Vías con más incierto: m² por (causa, detalle), estadística de imagen de los mayores
trozos y hoja de recortes.

Uso: python scripts/incierto_vias_peores.py <motor> <salida_dir> [--vias a,b] [--top 4]
Escribe <salida_dir>/<via>.png (recortes 200 px, incierto amarillo) y imprime una tabla.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import sys
from pathlib import Path

import numpy as np
import shapely
from PIL import Image, ImageDraw
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import from_origin
from shapely.geometry import shape

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from platinus import ciudad, diagnostico, raster  # noqa: E402

VIAS = ("boulevard-quiroga", "boulevard-francisco-serna", "carlos-quintero-arce", "calle-quijada",
        "calle-leandro-p.-gaxiola", "vado-del-rio", "avenida-mazatan", "boulevard-lazaro-cardenas",
        "paseo-rio-sonora-norte")  # fmt: skip
_T = Transformer.from_crs(4326, 32612, always_xy=True).transform


def _utm(g):
    return shapely.transform(shape(g), lambda c: np.column_stack(_T(c[:, 0], c[:, 1])))


def _imagen(c):
    return max(ciudad.imagenes(), key=lambda i: shapely.from_wkb(i["huella"]).contains(c) * 1 - i["gsd_m"])


def evidencia(geom, ref, img, medio=45.0):
    """Estadística de píxeles bajo `geom` y bajo el asfalto medido `ref` (misma vía) en la ventana."""
    c = geom.centroid
    g = img["gsd_m"]
    n = int(2 * medio / g)
    tr = from_origin(c.x - medio, c.y + medio, g, g)
    rgb, cob = raster.leer_grilla_utm(Path(img["ruta"]), tr, n, n)
    ok = cob & (rgb.sum(0) > 0)
    mg = rasterize([(geom, 1)], out_shape=(n, n), transform=tr, all_touched=True) > 0
    mr = (
        rasterize([(ref, 1)], out_shape=(n, n), transform=tr) > 0
        if not ref.is_empty
        else np.zeros((n, n), bool)
    )
    return rgb, diagnostico._stats(rgb, ok, mg), diagnostico._stats(rgb, ok, mr), tr, g, n


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("motor")
    p.add_argument("salida")
    p.add_argument("--vias", default=",".join(VIAS))
    p.add_argument("--top", type=int, default=4)
    a = p.parse_args(argv)
    base = Path(os.environ.get("PLATINUS_DATA_DIR", "data")) / "resultados" / a.motor
    Path(a.salida).mkdir(parents=True, exist_ok=True)
    for slug in a.vias.split(","):
        f = base / f"{slug}.json"
        if not f.exists():
            print(slug, "sin resultado")
            continue
        v = json.load(open(f))["vialidades"][0]
        gc = v["geometrias_categorias"]
        fs = gc["incierto"]["features"]
        tot = collections.Counter()
        for ft in fs:
            tot[(ft["properties"]["causa"], ft["properties"]["detalle"])] += ft["properties"]["area_m2"]
        print(f"## {slug} incierto={sum(tot.values()):.0f}")
        for k, m2 in tot.most_common(4):
            print(f"  {m2:8.0f} {k[0]}|{k[1]}")
        fs = sorted(fs, key=lambda x: -x["properties"]["area_m2"])[: a.top]
        medido = _utm(gc["medido"]) if gc.get("medido") else shapely.Polygon()
        tiles = []
        for ft in fs:
            g = _utm(ft["geometry"])
            c = g.centroid
            img = _imagen(c)
            rgb, e, er, tr, gs, n = evidencia(g, medido.intersection(c.buffer(80)), img)
            pr = ft["properties"]

            def s(x):
                return (
                    "-"
                    if x is None
                    else f"v{x['v']:.2f} pav{x['pav']:.2f} veg{x['veg']:.2f} som{x['sombra']:.2f}"
                )

            print(f"  [{pr['area_m2']:.0f} m2 {pr['detalle'][:26]}] trozo {s(e)} | asfalto {s(er)}")
            im = Image.fromarray(np.clip(np.moveaxis(rgb, 0, -1), 0, 255).astype("uint8")).resize((200, 200))
            d = ImageDraw.Draw(im)
            k = 200 / n
            for q in shapely.get_parts(g):
                if q.geom_type == "Polygon":
                    d.line(
                        [((x - tr.c) / gs * k, (tr.f - y) / gs * k) for x, y in q.exterior.coords],
                        fill=(255, 255, 0),
                    )
            d.text((2, 2), f"{pr['area_m2']:.0f} {pr['detalle'][:18]}", fill=(255, 255, 255))
            tiles.append(im)
        if tiles:
            hoja = Image.new("RGB", (200 * len(tiles), 200))
            for i, t in enumerate(tiles):
                hoja.paste(t, (200 * i, 0))
            hoja.save(Path(a.salida) / f"{slug}.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
