"""Hojas de contacto (baja resolución) de la ortofoto INEGI 2010 para una muestra de excesos de borde.

Cada recorte: 90 × 90 m centrado en el tramo, norte arriba; rojo = eje OSM, amarillo = borde v8 (semiancho) del lado del caso,
cian = distancia al objeto más cercano (tope), punto magenta = objeto Mapillary. Salida: PNG en la carpeta dada (fuera de git).
Uso: PLATINUS_DATA_DIR=... python scripts/excesos_recortes.py ids.txt carpeta_salida   (ids = filas 0-based de excesos_borde.csv)
"""
# ruff: noqa: E501

from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image, ImageDraw
from rasterio.windows import from_bounds

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from platinus import config  # noqa: E402

LADO_M, ESC, COLS, FILAS = 90.0, 2, 3, 2


def indice():
    """(bounds UTM, tif) leídos del propio GeoTIFF (la `huella_wgs84` del JSON es solo un punto de referencia)."""
    out = []
    for t in sorted((config.DATA_DIR / "ortofotos").glob("*.tif")):
        with rasterio.open(t) as ds:
            out.append((tuple(ds.bounds), t))
    return out


def tesela(idx, x, y):
    for (w, s, e, n), tif in idx:
        if w <= x <= e and s <= y <= n:
            return tif
    return None


def recorte(idx, r):
    x, y = float(r["cx"]), float(r["cy"])
    tif = tesela(idx, x, y)
    n_px = int(LADO_M * ESC)
    if tif is None:
        return Image.new("RGB", (n_px, n_px), (40, 40, 40))
    h = LADO_M / 2
    with rasterio.open(tif) as ds:
        win = from_bounds(x - h, y - h, x + h, y + h, ds.transform)
        a = ds.read(window=win, out_shape=(ds.count, n_px, n_px), boundless=True, fill_value=0)[:3]
    a = np.moveaxis(a, 0, -1).astype(float)
    lo, hi = np.percentile(a[a > 0], (2, 98)) if (a > 0).any() else (0, 1)
    img = Image.fromarray(np.clip((a - lo) / max(hi - lo, 1) * 255, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    ux, uy = float(r["ux"]), float(r["uy"])
    nx, ny = -uy, ux
    sg = 1 if r["lado"] == "izq" else -1

    def px(dx, dy):
        return (n_px / 2 + dx * ESC, n_px / 2 - dy * ESC)

    d.line([px(-40 * ux, -40 * uy), px(40 * ux, 40 * uy)], fill=(255, 0, 0), width=1)
    for s_m, col in ((float(r["semi_v8"]), (255, 255, 0)), (float(r["tope_m"]), (0, 255, 255))):
        d.line([px(-25 * ux + sg * s_m * nx, -25 * uy + sg * s_m * ny), px(25 * ux + sg * s_m * nx, 25 * uy + sg * s_m * ny)], fill=col, width=1)
    ox, oy = float(r["ox"]) - x, float(r["oy"]) - y
    c = px(ox, oy)
    d.ellipse([c[0] - 3, c[1] - 3, c[0] + 3, c[1] + 3], outline=(255, 0, 255))
    return img


def main() -> None:
    ids = [int(v) for v in Path(sys.argv[1]).read_text().split()]
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    filas = list(csv.DictReader((RAIZ / "docs" / "evaluacion" / "excesos_borde.csv").open()))
    idx = indice()
    n = COLS * FILAS
    for h in range(0, len(ids), n):
        lote = ids[h : h + n]
        t = int(LADO_M * ESC)
        hoja = Image.new("RGB", (COLS * t, FILAS * t))
        for k, i in enumerate(lote):
            im = recorte(idx, filas[i])
            ImageDraw.Draw(im).text((3, 3), str(i), fill=(255, 255, 255))
            hoja.paste(im, ((k % COLS) * t, (k // COLS) * t))
        hoja.save(out / f"hoja_{h // n:02d}.png")


if __name__ == "__main__":
    main()
