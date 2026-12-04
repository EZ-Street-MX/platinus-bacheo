"""Compuesto true-color mediano Sentinel-2 L2A 2025 (mar-jun, nubes <10 %) de la ciudad, 10 m, EPSG:32612.
Fuente: earth-search (Element84) + sentinel-cogs, asset `visual` (TCI) y `scl` para enmascarar nubes/sombras.
Uso: nice python scripts/s2_truecolor_2025.py  -> data/imagenes/s2_2025.tif (+ .json con escenas/fechas)."""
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
X0, Y1, W, H = 483400.0, 3242400.0, 3800, 4890  # rejilla 10 m que cubre -111.17,28.87 a -110.78,29.31
BBOX = [-111.17, 28.87, -110.78, 29.31]
MAX_POR_TILE = 6
MALAS_SCL = [0, 1, 3, 8, 9, 10, 11]  # sin dato, saturado, sombra, nubes, cirros, nieve


def _url(h: str) -> str:
    return "/vsicurl/" + h.replace("s3://sentinel-cogs/", "https://sentinel-cogs.s3.us-west-2.amazonaws.com/")


def _leer(url: str, bandas: list[int], nearest: bool) -> np.ndarray:
    with rasterio.open(url) as r:
        win = from_bounds(X0, Y1 - H * 10, X0 + W * 10, Y1, r.transform)
        return r.read(bandas, window=win, out_shape=(len(bandas), H, W), boundless=True, fill_value=0,
                      resampling=Resampling.nearest if nearest else Resampling.bilinear)


def main() -> None:
    dest = Path(os.environ.get("PLATINUS_DATA_DIR", RAIZ / "data")) / "imagenes"
    dest.mkdir(parents=True, exist_ok=True)
    body = {"collections": ["sentinel-2-l2a"], "bbox": BBOX, "limit": 200,
            "datetime": "2025-03-01T00:00:00Z/2025-06-30T23:59:59Z", "query": {"eo:cloud_cover": {"lt": 10}}}
    r = requests.post(STAC, json=body, timeout=60)
    r.raise_for_status()
    items = r.json()["features"]
    print(len(items), "escenas", flush=True)
    pila, usadas = [], []
    por_tile: dict[str, list] = {}
    for it in sorted(items, key=lambda i: i["properties"]["eo:cloud_cover"]):
        t = it["id"].split("_")[1]
        if len(por_tile.setdefault(t, [])) < MAX_POR_TILE:
            por_tile[t].append(it)  # las de menos nubes de cada tile (limita memoria y tiempo)
    items = [i for v in por_tile.values() for i in v]
    for it in sorted(items, key=lambda i: i["properties"]["datetime"]):
        a = it["assets"]
        if "visual" not in a or "scl" not in a:
            continue
        try:
            rgb = _leer(_url(a["visual"]["href"]), [1, 2, 3], False).astype("float32")
            scl = _leer(_url(a["scl"]["href"]), [1], True)[0]
        except Exception as e:  # noqa: BLE001
            print("falla", it["id"], e, flush=True)
            continue
        malo = np.isin(scl, MALAS_SCL) | (rgb.sum(0) == 0)
        if malo.all():
            continue
        rgb[:, malo] = 0
        pila.append(rgb.clip(1, 255).astype("uint8") * (~malo))  # 0 = enmascarado
        usadas.append({"id": it["id"], "fecha": it["properties"]["datetime"][:10]})
        print("ok", it["id"], int((~malo).sum()), flush=True)
    if not pila:
        sys.exit("sin escenas")
    med = np.zeros((3, H, W), "uint8")
    for f0 in range(0, H, 500):  # por franjas para limitar memoria
        bloque = np.stack([p[:, f0:f0 + 500].astype("float32") for p in pila])
        bloque[bloque == 0] = np.nan
        with np.errstate(all="ignore"):
            m = np.nanmedian(bloque, axis=0)
        med[:, f0:f0 + 500] = np.nan_to_num(m, nan=0).clip(0, 255).astype("uint8")
    perfil = {"driver": "GTiff", "count": 3, "dtype": "uint8", "width": W, "height": H, "crs": "EPSG:32612",
              "transform": from_origin(X0, Y1, 10, 10), "compress": "deflate", "tiled": True, "nodata": 0}
    with rasterio.open(dest / "s2_2025.tif", "w", **perfil) as dst:
        dst.write(med)
    fechas = sorted(u["fecha"] for u in usadas)
    (dest / "s2_2025.json").write_text(json.dumps(
        {"fuente": "Copernicus Sentinel-2 L2A (earth-search/sentinel-cogs), mediana true-color",
         "n_escenas": len(usadas), "fecha_ini": fechas[0], "fecha_fin": fechas[-1],
         "escenas": usadas}, indent=1))
    print("listo", dest / "s2_2025.tif")


if __name__ == "__main__":
    main()
