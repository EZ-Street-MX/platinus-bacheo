"""Ortofotos: validación, recorte a la zona (UTM 12N), teselado y mosaico de probabilidades (#8)."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import rasterio
from rasterio import features
from rasterio.enums import Resampling
from rasterio.shutil import copy as copiar_raster
from rasterio.transform import Affine, from_origin
from rasterio.vrt import WarpedVRT
from rasterio.warp import calculate_default_transform, reproject, transform_bounds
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
    fecha_hasta: str | None = None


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
        return Ortofoto(
            ruta, src.crs.to_string(), gsd, fecha, fuente, licencia, src.tags().get("PLATINUS_FECHA_HASTA")
        )


def construir_vrt(teselas: list[Path], destino: Path, *, carpeta_relativa: str, fecha_hasta=None) -> dict:
    """Mosaico virtual alineado en UTM, sin leer la imagen completa en memoria."""
    if not teselas:
        raise ValueError("El conjunto no tiene teselas")
    crs = rasterio.crs.CRS.from_string(config.CRS_CALCULO)
    entradas = []
    for ruta in teselas:
        info = abrir(ruta, fuente="", licencia="")
        if not np.isfinite(info.gsd_m) or info.gsd_m <= 0:
            raise ValueError("Una tesela tiene GSD inválido")
        with rasterio.open(ruta) as src:
            if src.driver != "GTiff":
                raise ValueError("Todas las teselas de entrada deben ser GeoTIFF")
            bounds = transform_bounds(src.crs, crs, *src.bounds)
            if not np.isfinite(bounds).all():
                raise ValueError("Una tesela tiene una extensión inválida")
            entradas.append((ruta, bounds, info.gsd_m, info.crs))
    paso = max(e[2] for e in entradas)
    cuadros = [
        (int(np.floor(o / paso)), int(np.floor(s / paso)), int(np.ceil(e / paso)), int(np.ceil(n / paso)))
        for _, (o, s, e, n), _, _ in entradas
    ]
    oeste = min(b[0] for b in cuadros)
    norte = max(b[3] for b in cuadros)
    ancho = max(b[2] for b in cuadros) - oeste
    alto = norte - min(b[1] for b in cuadros)
    vrt = ET.Element("VRTDataset", rasterXSize=str(ancho), rasterYSize=str(alto))
    ET.SubElement(vrt, "SRS").text = crs.to_wkt()
    ET.SubElement(vrt, "GeoTransform").text = f"{oeste * paso},{paso},0,{norte * paso},0,{-paso}"
    if fecha_hasta:
        meta = ET.SubElement(vrt, "Metadata")
        ET.SubElement(meta, "MDI", key="PLATINUS_FECHA_HASTA").text = fecha_hasta
    bandas = []
    for i, color in enumerate(("Red", "Green", "Blue"), 1):
        banda = ET.SubElement(vrt, "VRTRasterBand", dataType="Byte", band=str(i))
        ET.SubElement(banda, "ColorInterp").text = color
        ET.SubElement(banda, "NoDataValue").text = "0"
        bandas.append(banda)
    for (ruta, _, _, _), (o, s, e, n) in zip(entradas, cuadros, strict=True):
        w, h = e - o, n - s
        archivo_vrt = ruta.with_suffix(".vrt")
        with (
            rasterio.open(ruta) as src,
            WarpedVRT(
                src,
                crs=crs,
                transform=from_origin(o * paso, n * paso, paso, paso),
                width=w,
                height=h,
                nodata=0,
                dtype="uint8",
                resampling=Resampling.bilinear,
            ) as ventana,
        ):
            copiar_raster(ventana, archivo_vrt, driver="VRT")
        # La tesela y su VRT viajan juntas al directorio definitivo.
        arbol = ET.parse(archivo_vrt)
        origen = arbol.find(".//SourceDataset")
        if origen is None:
            raise ValueError("No fue posible guardar la referencia a una tesela")
        origen.text = ruta.name
        origen.set("relativeToVRT", "1")
        arbol.write(archivo_vrt, encoding="utf-8")
        for i, banda in enumerate(bandas, 1):
            ref = ET.SubElement(banda, "ComplexSource")
            ET.SubElement(ref, "SourceFilename", relativeToVRT="1").text = (
                carpeta_relativa + "/" + archivo_vrt.name
            )
            ET.SubElement(ref, "SourceBand").text = str(i)
            ET.SubElement(ref, "SrcRect", xOff="0", yOff="0", xSize=str(w), ySize=str(h))
            ET.SubElement(
                ref, "DstRect", xOff=str(o - oeste), yOff=str(norte - n), xSize=str(w), ySize=str(h)
            )
            ET.SubElement(ref, "NODATA").text = "0"
    ET.ElementTree(vrt).write(destino, encoding="utf-8")
    return {
        "gsd_m": paso,
        "crs": config.CRS_CALCULO,
        "teselas": [{"gsd_original_m": gsd, "crs_original": origen} for _, _, gsd, origen in entradas],
    }


def recortar(orto: Ortofoto, zona_utm: BaseGeometry, destino: Path) -> Path:
    """Recorta a la zona, reproyecta a EPSG:32612 (bilineal, GSD conservado); fuera de zona/imagen = 0."""
    gsd = orto.gsd_m
    minx, miny, maxx, maxy = zona_utm.bounds
    x0, y1 = np.floor(minx / gsd) * gsd, np.ceil(maxy / gsd) * gsd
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
