"""Referencia digitalizada sobre recortes de ortofoto (independiente del segmentador).

1) recortes: PNG con cuadrícula cada 10 m a lo largo del eje de una vialidad + JSON con su transformación.
2) poligono: vértices en píxeles (CSV: recorte,poligono,x,y) → GeoJSON WGS84 (unión; área en EPSG:32612).
Uso: python -m scripts.referencia_visual recortes --tif T --via NOMBRE --out data/ref
     python -m scripts.referencia_visual poligono --dir data/ref --csv data/ref/puntos.csv
"""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image, ImageDraw
from rasterio.enums import Resampling
from rasterio.warp import reproject, transform_bounds
from shapely.geometry import Polygon, box, mapping
from shapely.ops import unary_union

from platinus import config, corridor, geo


def recortes(tif: Path, via: str, out: Path, lado_m: float = 70.0, paso_m: float = 60.0, gsd_m: float = 0.12):
    out.mkdir(parents=True, exist_ok=True)
    corr = corridor.identificar(via)
    with rasterio.open(tif) as src:
        huella = box(*transform_bounds(src.crs, config.CRS_CALCULO, *src.bounds))
        eje = unary_union([v.linea for v in corr.vias if v.linea is not None]).intersection(huella)
        lineas = list(getattr(eje, "geoms", [eje]))
        centros = []
        for ln in lineas:
            n = max(1, int(ln.length // paso_m))
            centros += [ln.interpolate(i * paso_m + paso_m / 2) for i in range(n) if i * paso_m < ln.length]
        unicos = []  # ambas calzadas comparten recorte: descartar centros a < 0.8 paso
        for c in centros:
            if all(c.distance(u) >= 0.8 * paso_m for u in unicos):
                unicos.append(c)
        indice = []
        for i, c in enumerate(unicos):
            x0, y0 = c.x - lado_m / 2, c.y + lado_m / 2
            px = int(lado_m / gsd_m)
            tr = rasterio.transform.from_origin(x0, y0, gsd_m, gsd_m)
            dst = np.zeros((3, px, px), np.uint8)
            reproject(
                rasterio.band(src, [1, 2, 3]), dst, dst_transform=tr, dst_crs=config.CRS_CALCULO,
                resampling=Resampling.bilinear,
            )
            img = Image.fromarray(np.moveaxis(dst, 0, -1))
            d = ImageDraw.Draw(img)
            for m in range(0, int(lado_m) + 1, 10):
                p = int(m / gsd_m)
                d.line([(p, 0), (p, px)], fill=(255, 255, 0), width=1)
                d.line([(0, p), (px, p)], fill=(255, 255, 0), width=1)
                d.text((p + 2, 2), str(p), fill=(255, 255, 0))
                d.text((2, p + 2), str(p), fill=(255, 255, 0))
            nombre = f"r{i:02d}"
            img.save(out / f"{nombre}.png")
            indice.append({"id": nombre, "transform": list(tr)[:6], "px": px})
    (out / "recortes.json").write_text(json.dumps({"via": corr.nombre_osm, "recortes": indice}, indent=1))
    print(f"{len(indice)} recortes en {out}")


def poligono(carpeta: Path, archivo_csv: Path) -> dict:
    meta = {r["id"]: r for r in json.loads((carpeta / "recortes.json").read_text())["recortes"]}
    pts: dict[tuple[str, str], list[tuple[float, float]]] = {}
    with open(archivo_csv) as f:
        for fila in csv.DictReader(f):
            clave = (fila["recorte"], fila["poligono"])
            pts.setdefault(clave, []).append((float(fila["x"]), float(fila["y"])))
    polis = []
    for (rid, _), xy in pts.items():
        a = rasterio.Affine(*meta[rid]["transform"])
        lado = box(*rasterio.transform.array_bounds(meta[rid]["px"], meta[rid]["px"], a)[::-1][::-1])
        polis.append(Polygon([a * (x, y) for x, y in xy]).buffer(0).intersection(lado))
    ref = unary_union(polis)
    salida = {"type": "Feature", "properties": {"area_m2": round(ref.area, 1),
              "metodo": "digitalización visual por IA sobre recortes (no medición de campo)"},
              "geometry": geo.a_geojson(ref)}
    (carpeta / "referencia.geojson").write_text(json.dumps(salida))
    (carpeta / "referencia_utm.geojson").write_text(json.dumps(mapping(ref)))
    print(f"referencia: {ref.area:,.1f} m² en {len(polis)} polígonos")
    return salida


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sp = p.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("recortes")
    a.add_argument("--tif", type=Path, required=True)
    a.add_argument("--via", required=True)
    a.add_argument("--out", type=Path, default=Path("data/ref"))
    b = sp.add_parser("poligono")
    b.add_argument("--dir", type=Path, default=Path("data/ref"))
    b.add_argument("--csv", type=Path, required=True)
    args = p.parse_args()
    if args.cmd == "recortes":
        recortes(args.tif, args.via, args.out)
    else:
        poligono(args.dir, args.csv)
