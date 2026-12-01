"""Ortofotos: validación, recorte a la zona (UTM 12N), teselado y mosaico de probabilidades (#8)."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from rasterio import features
from rasterio.enums import Resampling
from rasterio.transform import Affine, from_origin
from rasterio.warp import calculate_default_transform, reproject
from rasterio.windows import Window
from shapely.geometry.base import BaseGeometry

from . import config


@dataclass
class Ortofoto:
    ruta: Path
    crs: str
    gsd_m: float
    fecha: str | None
    fuente: str
    licencia: str


@dataclass
class Tesela:
    ventana: Window
    transform: Affine
    array: np.ndarray  # (H, W, C) uint8


def abrir(ruta: Path, *, fuente: str, licencia: str, fecha: str | None = None) -> Ortofoto:
    """Abre y valida una ortofoto; falla con mensaje claro si no está georreferenciada."""
    ruta = Path(ruta)
    with rasterio.open(ruta) as src:
        if src.crs is None:
            raise ValueError(f"{ruta.name}: sin CRS; la imagen no está georreferenciada")
        if src.transform == Affine.identity() or src.transform.a == 0 or src.transform.e == 0:
            raise ValueError(f"{ruta.name}: transformación identidad/degenerada; no está georreferenciada")
        if src.count < 3:
            raise ValueError(f"{ruta.name}: se requieren al menos 3 bandas (RGB), hay {src.count}")
        destino = rasterio.crs.CRS.from_string(config.CRS_CALCULO)
        if src.crs == destino:
            gsd = float(abs(src.transform.a))
        else:
            tr, _, _ = calculate_default_transform(src.crs, destino, src.width, src.height, *src.bounds)
            gsd = float(abs(tr.a))
        return Ortofoto(ruta, src.crs.to_string(), gsd, fecha, fuente, licencia)


def recortar(orto: Ortofoto, zona_utm: BaseGeometry, destino: Path) -> Path:
    """Recorta a la zona, reproyecta a EPSG:32612 (bilineal, GSD conservado); fuera de zona/imagen = 0."""
    gsd = orto.gsd_m
    minx, miny, maxx, maxy = zona_utm.bounds
    x0, y1 = np.floor(minx / gsd) * gsd, np.ceil(maxy / gsd) * gsd
    with rasterio.open(orto.ruta) as src:
        t = src.transform
        if (  # ya en UTM sin rotación: usar la malla propia evita el remuestreo que difumina los bordes
            src.crs == config.CRS_CALCULO and t.b == 0 and t.d == 0
            and np.isclose(t.a, gsd) and np.isclose(-t.e, gsd)
        ):
            x0 = t.c + np.floor((minx - t.c) / gsd) * gsd
            y1 = t.f - np.floor((t.f - maxy) / gsd) * gsd
    ancho = max(1, int(np.ceil((maxx - x0) / gsd)))
    alto = max(1, int(np.ceil((y1 - miny) / gsd)))
    transform = from_origin(x0, y1, gsd, gsd)
    with rasterio.open(orto.ruta) as src:
        out = np.zeros((3, alto, ancho), np.uint8)
        for i in range(3):
            reproject(
                rasterio.band(src, i + 1),
                out[i],
                src_transform=src.transform,
                src_crs=src.crs,
                dst_transform=transform,
                dst_crs=config.CRS_CALCULO,
                resampling=Resampling.bilinear,
                src_nodata=src.nodata,
                dst_nodata=0,
            )
    dentro = features.rasterize(
        [(zona_utm, 1)], out_shape=(alto, ancho), transform=transform, fill=0, dtype="uint8"
    )
    out *= dentro.astype(np.uint8)[None]
    destino = Path(destino)
    with rasterio.open(
        destino, "w", driver="GTiff", height=alto, width=ancho, count=3, dtype="uint8",
        crs=config.CRS_CALCULO, transform=transform, nodata=0, compress="deflate",
    ) as dst:  # fmt: skip
        dst.write(out)
    return destino


def _inicios(n: int, tam: int, paso: int) -> list[int]:
    if n <= tam:
        return [0]
    ini = list(range(0, n - tam, paso))
    ini.append(n - tam)
    return ini


def teselas(ruta: Path, tam_px: int = 512, solape_px: int = 64) -> Iterator[Tesela]:
    """Ventanas con solape cubriendo todo el ráster; lectura por ventana."""
    if solape_px >= tam_px:
        raise ValueError("solape_px debe ser menor que tam_px")
    paso = tam_px - solape_px
    with rasterio.open(ruta) as src:
        for r in _inicios(src.height, tam_px, paso):
            for c in _inicios(src.width, tam_px, paso):
                win = Window(c, r, min(tam_px, src.width - c), min(tam_px, src.height - r))
                arr = src.read([1, 2, 3], window=win)
                yield Tesela(win, src.window_transform(win), np.moveaxis(arr, 0, -1))


def _pesos(h: int, w: int) -> np.ndarray:
    """Pesos > 0 que decrecen linealmente hacia el borde."""
    fy = np.minimum(np.arange(h) + 1, h - np.arange(h)).astype(np.float32)
    fx = np.minimum(np.arange(w) + 1, w - np.arange(w)).astype(np.float32)
    return np.outer(fy, fx)


def mosaico(probs: Iterable[tuple[Tesela, np.ndarray]], ruta_ref: Path, destino: Path) -> Path:
    """Fusiona (K,H,W) float32 por tesela con promedio ponderado; 0 donde no hay cobertura."""
    with rasterio.open(ruta_ref) as ref:
        h, w, perfil_crs, perfil_tr = ref.height, ref.width, ref.crs, ref.transform
    acum = peso = None
    for tesela, p in probs:
        p = np.asarray(p, np.float32)
        if acum is None:
            acum = np.zeros((p.shape[0], h, w), np.float32)
            peso = np.zeros((h, w), np.float32)
        v = tesela.ventana
        r, c, th, tw = int(v.row_off), int(v.col_off), int(v.height), int(v.width)
        if p.shape[1:] != (th, tw):
            raise ValueError("probabilidades y ventana de la tesela difieren de tamaño")
        pw = _pesos(th, tw)
        acum[:, r : r + th, c : c + tw] += p * pw
        peso[r : r + th, c : c + tw] += pw
    if acum is None:
        raise ValueError("no hay teselas para fusionar")
    out = np.divide(acum, peso, out=np.zeros_like(acum), where=peso > 0).astype(np.float32)
    destino = Path(destino)
    with rasterio.open(
        destino, "w", driver="GTiff", height=h, width=w, count=out.shape[0], dtype="float32",
        crs=perfil_crs, transform=perfil_tr, compress="deflate",
    ) as dst:  # fmt: skip
        dst.write(out)
    return destino
