# ruff: noqa: E501
"""Compuesto mediano Sentinel-2 L2A de B02, B04, B8A, B11, B12 (reflectancia 0-1) a 20 m, EPSG:32612 (docs/research/swir-incierto.md).
Fuente: earth-search + sentinel-cogs, `scl` para enmascarar nubes/sombras. Salida: data/imagenes/s2_swir_<etiqueta>.tif (5 bandas float32) + .json.
Uso: nice python scripts/s2_swir_compuesto.py <etiqueta> <ini> <fin> [max_por_tile=8]   p.ej. 2017_18 2017-03-01 2018-06-30"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import rasterio
import requests
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.windows import from_bounds

RAIZ = Path(__file__).resolve().parent.parent
STAC = "https://earth-search.aws.element84.com/v1/search"
X0, Y1, W, H, PX = 483400.0, 3242400.0, 1900, 2445, 20.0
BBOX = [-111.17, 28.87, -110.78, 29.31]
MALAS_SCL = [0, 1, 3, 8, 9, 10, 11]
ASSETS = ["blue", "red", "nir08", "swir16", "swir22"]  # B02 B04 B8A B11 B12


def _url(h: str) -> str:
    return "/vsicurl/" + h.replace("s3://sentinel-cogs/", "https://sentinel-cogs.s3.us-west-2.amazonaws.com/")


def _leer(url: str, nearest: bool) -> np.ndarray:
    with rasterio.open(url) as r:
        win = from_bounds(X0, Y1 - H * PX, X0 + W * PX, Y1, r.transform)
        return r.read(1, window=win, out_shape=(H, W), boundless=True, fill_value=0,
                      resampling=Resampling.nearest if nearest else Resampling.average)


def main() -> None:
    etq, ini, fin = sys.argv[1:4]
    maxt = int(sys.argv[4]) if len(sys.argv) > 4 else 8
    dest = Path(os.environ.get("PLATINUS_DATA_DIR", RAIZ / "data")) / "imagenes"
    dest.mkdir(parents=True, exist_ok=True)
    body = {"collections": ["sentinel-2-l2a"], "bbox": BBOX, "limit": 200,
            "datetime": f"{ini}T00:00:00Z/{fin}T23:59:59Z", "query": {"eo:cloud_cover": {"lt": 10}}}
    r = requests.post(STAC, json=body, timeout=60)
    r.raise_for_status()
    items = r.json()["features"]
    print(len(items), "escenas", flush=True)
    por_tile: dict[str, list] = {}
    for it in sorted(items, key=lambda i: i["properties"]["eo:cloud_cover"]):
        t = it["id"].split("_")[1]
        if len(por_tile.setdefault(t, [])) < maxt:
            por_tile[t].append(it)
    items = sorted((i for v in por_tile.values() for i in v), key=lambda i: i["properties"]["datetime"])
    pila, usadas = [], []
    for it in items:
        a = it["assets"]
        if "scl" not in a or any(k not in a for k in ASSETS):
            continue
        try:
            scl = _leer(_url(a["scl"]["href"]), True)
            bandas = np.stack([_leer(_url(a[k]["href"]), False) for k in ASSETS]).astype("float32")
        except Exception as e:  # noqa: BLE001
            print("falla", it["id"], e, flush=True)
            continue
        off = -1000.0 if it["properties"].get("s2:processing_baseline", "04.00") >= "04.00" else 0.0
        refl = (bandas + off) / 10000.0
        malo = np.isin(scl, MALAS_SCL) | (bandas.min(0) <= 0)
        if malo.all():
            continue
        refl[:, malo] = np.nan
        pila.append(refl.astype("float32"))
        usadas.append({"id": it["id"], "fecha": it["properties"]["datetime"][:10], "baseline": it["properties"].get("s2:processing_baseline")})
        print("ok", it["id"], int((~malo).sum()), flush=True)
    if not pila:
        sys.exit("sin escenas")
    med = np.full((5, H, W), np.nan, "float32")
    for f0 in range(0, H, 400):
        bl = np.stack([p[:, f0:f0 + 400] for p in pila])
        with np.errstate(all="ignore"):
            med[:, f0:f0 + 400] = np.nanmedian(bl, axis=0)
    perfil = {"driver": "GTiff", "count": 5, "dtype": "float32", "width": W, "height": H, "crs": "EPSG:32612",
              "transform": from_origin(X0, Y1, PX, PX), "compress": "deflate", "tiled": True, "nodata": float("nan")}
    with rasterio.open(dest / f"s2_swir_{etq}.tif", "w", **perfil) as d:
        d.write(med)
        d.descriptions = ("B02", "B04", "B8A", "B11", "B12")
    (dest / f"s2_swir_{etq}.json").write_text(json.dumps(
        {"fuente": "Sentinel-2 L2A earth-search/sentinel-cogs, mediana, 20 m", "ini": ini, "fin": fin,
         "n_escenas": len(usadas), "escenas": usadas}, indent=1))
    print("listo", len(usadas))


if __name__ == "__main__":
    main()
