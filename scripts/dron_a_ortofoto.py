"""Ejecuta ODM localmente y genera un GeoTIFF COG para cargar a PLATINUS."""

import argparse
import os
import subprocess
import tempfile
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import httpx
import rasterio
from rasterio.shutil import copy
from rasterio.warp import Resampling, calculate_default_transform, reproject

from platinus import config

_IMAGEN_ODM = "opendronemap/odm:latest"


def generar_cog(origen: Path, destino: Path):
    crs = config.CRS_CALCULO
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destino.parent) as tmp, rasterio.open(origen) as src:
        if not src.crs or src.count < 3:
            raise ValueError("ODM debe producir al menos tres bandas georreferenciadas")
        tr, w, h = calculate_default_transform(src.crs, crs, src.width, src.height, *src.bounds)
        base = Path(tmp) / "utm.tif"
        cog = Path(tmp) / "ortofoto.tif"
        with rasterio.open(
            base,
            "w",
            driver="GTiff",
            crs=crs,
            transform=tr,
            width=w,
            height=h,
            count=src.count,
            dtype=src.dtypes[0],
            tiled=True,
            compress="deflate",
            BIGTIFF="IF_SAFER",
            nodata=src.nodata,
        ) as dst:
            dst.colorinterp = src.colorinterp
            for i in src.indexes:
                reproject(
                    rasterio.band(src, i),
                    rasterio.band(dst, i),
                    resampling=Resampling.bilinear,
                    warp_mem_limit=128,
                )
        copy(base, cog, driver="COG", COMPRESS="DEFLATE", BLOCKSIZE=512, BIGTIFF="IF_SAFER")
        cog.replace(destino)


def registrar(ruta, url, fecha):
    u = urlparse(url)
    if u.scheme != "https" and not (u.scheme == "http" and u.hostname in {"localhost", "127.0.0.1", "::1"}):
        raise ValueError("Usa HTTPS o un servidor HTTP local de PLATINUS")
    password = os.environ.get("PLATINUS_PASSWORD")
    with ruta.open("rb") as f:
        datos = {"fuente": "dron propio", "licencia": "propia"}
        if fecha:
            datos["fecha"] = fecha.isoformat()
        auth = ("platinus", password) if password else None
        r = httpx.post(
            url.rstrip("/") + "/api/ortofotos",
            data=datos,
            files={"archivo": (ruta.name, f, "image/tiff")},
            auth=auth,
            timeout=180,
        )
    r.raise_for_status()
    return r.json()["id"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("proyecto", type=Path, help="directorio de ODM con subcarpeta images")
    p.add_argument("destino", type=Path)
    p.add_argument("--gsd-cm", type=float, default=5)
    p.add_argument("--imagen-odm", default=_IMAGEN_ODM)
    p.add_argument("--solo-convertir", action="store_true", help="reutilizar el GeoTIFF que ya produjo ODM")
    p.add_argument("--platinus", help="URL de PLATINUS para registrar el archivo")
    p.add_argument("--fecha", type=date.fromisoformat)
    a = p.parse_args()
    if not 0 < a.gsd_cm <= 5:
        p.error("El GSD debe ser mayor que cero y de hasta 5 cm")
    proyecto = a.proyecto.resolve(strict=True)
    if not a.solo_convertir:
        if not (proyecto / "images").is_dir():
            p.error("Falta la subcarpeta images de ODM")
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "-v",
                f"{proyecto.parent}:/datasets",
                a.imagen_odm,
                "--project-path",
                "/datasets",
                "--orthophoto-resolution",
                str(a.gsd_cm),
                proyecto.name,
            ],
            check=True,
        )
    origen = proyecto / "odm_orthophoto" / "odm_orthophoto.tif"
    generar_cog(origen, a.destino)
    print(a.destino)
    if a.platinus:
        print(f"Ortofoto registrada: {registrar(a.destino, a.platinus, a.fecha)}")


if __name__ == "__main__":
    main()
