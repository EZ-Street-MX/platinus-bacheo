"""Ortofotos: validación, recorte a la zona (UTM 12N), teselado y mosaico de probabilidades (#8)."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import quoteattr

import numpy as np
import rasterio
from rasterio import features
from rasterio.enums import Resampling
from rasterio.transform import Affine, from_origin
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
    teselas: list[dict] = field(default_factory=list)  # metadatos por tesela si es mosaico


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


def mosaico(
    probs: Iterable[tuple[Tesela, np.ndarray]], ruta_ref: Path, destino: Path, *,
    compress: str | None = "deflate",
) -> Path:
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
    np.divide(acum, peso, out=acum, where=peso > 0)
    destino = Path(destino)
    with rasterio.open(
        destino, "w", driver="GTiff", height=h, width=w, count=acum.shape[0], dtype="float32",
        crs=perfil_crs, transform=perfil_tr, **({"compress": compress} if compress else {}),
    ) as dst:  # fmt: skip
        dst.write(acum)
    return destino


def _fecha_rango(fechas: list[str | None]) -> tuple[str | None, str | None]:
    validas = sorted(f for f in fechas if f)
    return (validas[0], validas[-1]) if validas else (None, None)


def abrir_conjunto(
    rutas: list[Path], destino: Path, *, fuente: str, licencia: str,
    fechas: dict[str, str | None] | None = None, fecha: str | None = None, tol_gsd: float = 0.05,
) -> Ortofoto:
    """Mosaico VRT (sin copiar píxeles) de varios GeoTIFF; escribe el VRT en `destino`.

    Teselas en otro CRS se reproyectan a EPSG:32612 sobre la malla del mosaico (GeoTIFF junto al VRT).
    Rutas del VRT relativas a `destino`. GSD no homogéneos (> tol_gsd relativo) se rechazan.
    Huecos entre teselas quedan sin dato (nodata 0) y `medir` los reporta como fuera de imagen.
    """
    rutas = [Path(r) for r in rutas]
    destino = Path(destino)
    if not rutas:
        raise ValueError("no hay GeoTIFF para el mosaico")
    fechas = fechas or {}
    ortos = [abrir(r, fuente=fuente, licencia=licencia, fecha=fechas.get(r.name, fecha)) for r in rutas]
    gsds = sorted(o.gsd_m for o in ortos)
    gsd = gsds[len(gsds) // 2]
    if any(abs(g - gsd) / gsd > tol_gsd for g in gsds):
        raise ValueError(f"GSD no homogéneos en las teselas ({gsds[0]:.4f}–{gsds[-1]:.4f} m/px)")
    utm = rasterio.crs.CRS.from_string(config.CRS_CALCULO)
    ref = next((o for o in ortos if o.crs == utm.to_string()), None)
    cajas = []
    for o in ortos:
        with rasterio.open(o.ruta) as src:
            if src.crs == utm:
                cajas.append(tuple(src.bounds))
            else:
                cajas.append(transform_bounds(src.crs, utm, *src.bounds))
    if ref is not None:
        with rasterio.open(ref.ruta) as src:
            ox, oy = src.transform.c, src.transform.f
    else:
        ox, oy = cajas[0][0], cajas[0][3]
    minx, maxx = min(c[0] for c in cajas), max(c[2] for c in cajas)
    miny, maxy = min(c[1] for c in cajas), max(c[3] for c in cajas)
    x0 = ox + np.floor((minx - ox) / gsd + 1e-6) * gsd
    y1 = oy - np.floor((oy - maxy) / gsd + 1e-6) * gsd
    ancho = int(np.ceil((maxx - x0) / gsd - 1e-6))
    alto = int(np.ceil((y1 - miny) / gsd - 1e-6))
    fuentes: list[tuple[Path, int, int, int, int]] = []
    meta: list[dict] = []
    for o, caja in zip(ortos, cajas, strict=True):
        ruta = o.ruta
        with rasterio.open(ruta) as src:
            alineada = (
                src.crs == utm and src.transform.b == 0 and src.transform.d == 0
                and np.isclose(src.transform.a, gsd, rtol=1e-4)
                and np.isclose(-src.transform.e, gsd, rtol=1e-4)
                and np.isclose((src.transform.c - x0) / gsd, round((src.transform.c - x0) / gsd), atol=1e-3)
                and np.isclose((y1 - src.transform.f) / gsd, round((y1 - src.transform.f) / gsd), atol=1e-3)
            )
            reproyectada = not alineada
            if alineada:
                c0 = round((src.transform.c - x0) / gsd)
                r0 = round((y1 - src.transform.f) / gsd)
                w, h = src.width, src.height
            else:
                c0 = max(0, int(np.floor((caja[0] - x0) / gsd)))
                r0 = max(0, int(np.floor((y1 - caja[3]) / gsd)))
                w = min(ancho, int(np.ceil((caja[2] - x0) / gsd))) - c0
                h = min(alto, int(np.ceil((y1 - caja[1]) / gsd))) - r0
                tr = from_origin(x0 + c0 * gsd, y1 - r0 * gsd, gsd, gsd)
                ruta = destino.parent / f"{destino.stem}_{o.ruta.stem}_utm.tif"
                datos = np.zeros((3, h, w), np.uint8)
                for i in range(3):
                    reproject(
                        rasterio.band(src, i + 1), datos[i], src_transform=src.transform, src_crs=src.crs,
                        dst_transform=tr, dst_crs=utm, resampling=Resampling.bilinear,
                        src_nodata=src.nodata, dst_nodata=0,
                    )
        if reproyectada:
            with rasterio.open(
                ruta, "w", driver="GTiff", height=h, width=w, count=3, dtype="uint8",
                crs=utm, transform=tr, nodata=0, compress="deflate",
            ) as dst:  # fmt: skip
                dst.write(datos)
        fuentes.append((ruta, c0, r0, w, h))
        meta.append({
            "archivo": o.ruta.name, "fecha": o.fecha, "fuente": o.fuente, "crs_origen": o.crs,
            "gsd_m": o.gsd_m, "reproyectada": reproyectada,
        })
    bandas = []
    for b in (1, 2, 3):
        src_xml = "".join(
            '<ComplexSource><SourceFilename relativeToVRT="1">'
            f"{_xml(r.name)}</SourceFilename><SourceBand>{b}</SourceBand>"
            f'<SrcRect xOff="0" yOff="0" xSize="{w}" ySize="{h}"/>'
            f'<DstRect xOff="{c0}" yOff="{r0}" xSize="{w}" ySize="{h}"/>'
            "<NODATA>0</NODATA></ComplexSource>"
            for r, c0, r0, w, h in fuentes
        )
        color = ("Red", "Green", "Blue")[b - 1]
        bandas.append(
            f'<VRTRasterBand dataType="Byte" band="{b}"><NoDataValue>0</NoDataValue>'
            f"<ColorInterp>{color}</ColorInterp>{src_xml}</VRTRasterBand>"
        )
    gt = ", ".join(repr(float(v)) for v in (x0, gsd, 0, y1, 0, -gsd))
    destino.write_text(
        f'<VRTDataset rasterXSize="{ancho}" rasterYSize="{alto}"><SRS>{_xml(utm.to_wkt())}</SRS>'
        f"<GeoTransform>{gt}</GeoTransform>{''.join(bandas)}</VRTDataset>",
        encoding="utf-8",
    )
    fmin, _ = _fecha_rango([m["fecha"] for m in meta])
    return Ortofoto(destino, utm.to_string(), float(gsd), fmin, fuente, licencia, meta)


def _xml(texto: str) -> str:
    return quoteattr(texto)[1:-1]


def leer_grilla_utm(ruta: Path, transform: Affine, ancho: int, alto: int):
    """Lee RGB y cobertura sobre una cuadrícula UTM acotada por el llamador."""
    from rasterio.enums import ColorInterp
    from rasterio.vrt import WarpedVRT

    with rasterio.open(ruta) as fuente, WarpedVRT(
        fuente, crs=config.CRS_CALCULO, transform=transform, width=ancho, height=alto,
        resampling=Resampling.bilinear, add_alpha=ColorInterp.alpha not in fuente.colorinterp,
    ) as vrt:
        datos = vrt.read([1, 2, 3], out_dtype="float32")
        cobertura = vrt.dataset_mask() > 0
    return datos, cobertura
