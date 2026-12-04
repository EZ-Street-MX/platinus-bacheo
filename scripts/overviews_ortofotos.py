"""Overviews EXTERNAS (<hoja>.tif.ovr, deflate) de las ortofotos para teselas rápidas a zoom bajo.
No modifica los .tif originales (TIFF_USE_OVR=YES). Idempotente: salta hojas con .ovr.
Uso: nice python scripts/overviews_ortofotos.py [patrón glob bajo data/, def. ortofotos/*.tif]"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import rasterio
from rasterio.enums import Resampling

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ)]
from platinus import config  # noqa: E402


def main(patron: str = "ortofotos/*.tif") -> None:
    t0 = time.time()
    hechas = 0
    for r in sorted(config.DATA_DIR.glob(patron)):
        if r.with_name(r.name + ".ovr").exists():
            continue
        with rasterio.Env(TIFF_USE_OVR="YES", COMPRESS_OVERVIEW="DEFLATE", GDAL_NUM_THREADS="2"):
            with rasterio.open(r, "r+") as src:
                niveles = [f for f in (2, 4, 8, 16, 32, 64, 128) if max(src.width, src.height) // f >= 64]
                src.build_overviews(niveles, Resampling.average)
        hechas += 1
    print(f"{hechas} hojas con overviews externas en {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main(*sys.argv[1:2])
