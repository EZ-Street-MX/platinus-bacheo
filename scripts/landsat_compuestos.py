"""Compuestos Landsat (mediana mar-jun, 30 m) para la rejilla S2: L5 2010 (antes) y L8 2017 (después).

Fuente: USGS Landsat Collection 2 L2 vía Planetary Computer (STAC + SAS gratuito). Salida:
data/landsat/compuesto_{l5_2010,l8_2017}_<x0>_<y1>_<w>x<h>.npz: B02,B03,B04,B08,B11 (reflectancia 0-1)
y n_validas. Uso: python scripts/landsat_compuestos.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import requests

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ)]

from platinus import config  # noqa: E402

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
SAS = "https://planetarycomputer.microsoft.com/api/sas/v1/token/landsateuwest/landsat-c2"
GX, GY, W10, H10, RES = 491820.0, 3230870.0, 1971, 2200, 30
W, H = W10 // 3, H10 // 3
BANDAS = ("blue", "green", "red", "nir08", "swir16")
SALIDA = ("B02", "B03", "B04", "B08", "B11")
CONF = {
    "l5_2010": (
        "landsat-5",
        [("2010-03-01", "2010-06-30"), ("2009-03-01", "2009-06-30"), ("2011-03-01", "2011-06-30")],
    ),
    "l8_2017": ("landsat-8", [("2017-03-01", "2017-06-30")]),
}
MAX_ESCENAS = 8


def escenas(plataforma: str, rango: tuple[str, str]) -> list[dict]:
    body = {
        "collections": ["landsat-c2-l2"],
        "bbox": [-111.09, 29.0, -110.88, 29.21],
        "datetime": f"{rango[0]}/{rango[1]}",
        "query": {"platform": {"eq": plataforma}, "eo:cloud_cover": {"lt": 15}},
        "limit": 50,
    }
    r = requests.post(STAC, json=body, timeout=60)
    r.raise_for_status()
    return r.json()["features"]


def _leer(url: str, token: str, nn: bool) -> np.ndarray:
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.windows import from_bounds

    with rasterio.open("/vsicurl/" + url + "?" + token) as r:
        assert r.crs.to_epsg() == 32612, r.crs
        win = from_bounds(GX, GY - H * RES, GX + W * RES, GY, r.transform)
        return r.read(
            1,
            window=win,
            out_shape=(H, W),
            boundless=True,
            fill_value=0,
            resampling=Resampling.nearest if nn else Resampling.bilinear,
        ).astype("float32")


def compuesto(nombre: str) -> Path:
    import rasterio

    plat, rangos = CONF[nombre]
    ruta = config.DATA_DIR / "landsat" / f"compuesto_{nombre}_{int(GX)}_{int(GY)}_{W}x{H}.npz"
    if ruta.exists():
        return ruta
    items = []
    for rg in rangos:
        items += escenas(plat, rg)
        if len(items) >= 4:
            break
    items = sorted(items, key=lambda i: i["properties"]["eo:cloud_cover"])[:MAX_ESCENAS]
    print(nombre, len(items), "escenas", [i["id"][-17:-9] for i in items], flush=True)
    token = requests.get(SAS, timeout=30).json()["token"]
    env = {
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".TIF,.tif",
        "GDAL_HTTP_MAX_RETRY": "4",
        "GDAL_HTTP_RETRY_DELAY": "2",
    }
    if os.getenv("HTTPS_PROXY"):
        env.update(
            GDAL_HTTP_PROXY=os.environ["HTTPS_PROXY"],
            CPL_CURL_CA_BUNDLE=os.getenv("CPL_CURL_CA_BUNDLE", "/root/.ccr/ca-bundle.crt"),
        )
    cubos = {b: np.full((len(items), H, W), np.nan, "float32") for b in SALIDA}
    with rasterio.Env(**env):
        for k, it in enumerate(items):
            a = it["assets"]
            qa = _leer(a["qa_pixel"]["href"], token, True).astype("uint16")
            # bits: 0 relleno, 1 nube dilatada, 2 cirro, 3 nube, 4 sombra de nube
            malo = (qa & 0b11111) != 0
            for src, dst in zip(BANDAS, SALIDA, strict=True):
                v = _leer(a[src]["href"], token, False)
                refl = v * 0.0000275 - 0.2
                cubos[dst][k] = np.where(malo | (v <= 0), np.nan, refl)
            print("  ok", it["id"], flush=True)
    comp = {b: np.nanmedian(c, axis=0).astype("float32") for b, c in cubos.items()}
    comp["n_validas"] = np.sum(np.isfinite(cubos["B04"]), axis=0).astype("int16")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(ruta, **comp)
    return ruta


if __name__ == "__main__":
    for n in CONF:
        print(compuesto(n))
