"""QA visual (issue #124): contornos por categoría sobre las ortofotos registradas.

Revisión visual opcional; no forma parte del cálculo.
Uso: python scripts/qa_visual.py "<vialidad>" [--json archivo] [--salida dir]
"""

from __future__ import annotations

import argparse
import html
import json
import math
import sys
from pathlib import Path

import numpy as np
import rasterio
import shapely
from PIL import Image
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject, transform_bounds
from shapely.geometry import box, shape
from shapely.ops import unary_union

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from platinus import geo  # noqa: E402

AVISO = "revisión visual opcional; no forma parte del cálculo"
COLORES = {  # orden de dibujo: el último queda encima
    "excluido": (128, 128, 128),
    "incierto": (255, 255, 0),
    "inferido": (0, 255, 255),
    "medido": (255, 0, 0),
}
MAX_PX = 1500
GSD_MAX_M = 1.0
MARGEN_M = 30.0


def geometrias_utm(vialidad: dict) -> dict:
    """geometrias_categorias (GeoJSON WGS84) -> shapely UTM 32612, solo las no vacías."""
    t = Transformer.from_crs(4326, 32612, always_xy=True).transform
    out = {}
    for k, v in (vialidad.get("geometrias_categorias") or {}).items():
        if v:
            g = shapely.transform(shape((lambda g: g.get("geometry", g))(geo.geometria_plana(v))), lambda a: np.column_stack(t(a[:, 0], a[:, 1])))
            if not g.is_empty:
                out[k] = g
    return out


def _gsd_m(src) -> float:
    b = transform_bounds(src.crs, "EPSG:32612", *src.bounds)
    return max((b[2] - b[0]) / src.width, (b[3] - b[1]) / src.height)


def hojas_que_cubren(area, carpeta: Path) -> list[Path]:
    hojas = []
    for f in sorted(Path(carpeta).glob("*.tif")):
        try:
            with rasterio.open(f) as s:
                if s.crs and box(*transform_bounds(s.crs, "EPSG:32612", *s.bounds)).intersects(area):
                    hojas.append(f)
        except rasterio.errors.RasterioIOError:
            continue
    return hojas


def teselas(bounds, gsd: float, max_px: int = MAX_PX) -> list[tuple[float, float, int, int]]:
    """Mosaicos (x0, y_top, ancho_px, alto_px) <= max_px; se parte a lo largo de la dimensión mayor."""
    x0, y0, x1, y1 = bounds
    w, h = math.ceil((x1 - x0) / gsd), math.ceil((y1 - y0) / gsd)
    nx, ny = math.ceil(w / max_px), math.ceil(h / max_px)
    pw, ph = math.ceil(w / nx), math.ceil(h / ny)
    return [
        (x0 + i * pw * gsd, y1 - j * ph * gsd, min(pw, w - i * pw), min(ph, h - j * ph))
        for j in range(ny)
        for i in range(nx)
    ]


def _fondo(hojas: list[Path], tr, w: int, h: int) -> np.ndarray:
    img = np.zeros((3, h, w), "uint8")
    caja = box(*rasterio.transform.array_bounds(h, w, tr))
    for f in hojas:
        with rasterio.open(f) as s:
            if not box(*transform_bounds(s.crs, "EPSG:32612", *s.bounds)).intersects(caja):
                continue
            n = min(s.count, 3)
            tmp = np.zeros_like(img)
            reproject(
                rasterio.band(s, list(range(1, n + 1))), tmp[:n], dst_transform=tr,
                dst_crs="EPSG:32612", resampling=Resampling.bilinear,
            )  # fmt: skip
            if n == 1:
                tmp[1:] = tmp[0]
            img = np.where(tmp.sum(0) > 0, tmp, img)
    return img


def dibujar_tesela(hojas, geoms: dict, tesela, gsd: float) -> Image.Image:
    x0, yt, w, h = tesela
    tr = from_origin(x0, yt, gsd, gsd)
    rgb = _fondo(hojas, tr, w, h).transpose(1, 2, 0).copy()
    caja = box(x0, yt - h * gsd, x0 + w * gsd, yt).buffer(2)
    for k, col in COLORES.items():
        g = geoms.get(k)
        if g is None or not g.intersects(caja):
            continue
        partes = [p.boundary for p in shapely.get_parts(g) if p.geom_type in ("Polygon", "MultiPolygon")]
        borde = unary_union(partes).intersection(caja).buffer(max(0.6, 1.2 * gsd))
        if borde.is_empty:
            continue
        m = rasterize([borde], (h, w), transform=tr).astype(bool)
        rgb[m] = col
    return Image.fromarray(rgb)


def generar(vialidad: dict, salida: Path, carpeta_orto: Path) -> dict:
    salida = Path(salida)
    salida.mkdir(parents=True, exist_ok=True)
    geoms = geometrias_utm(vialidad)
    nucleo = [geoms[k] for k in ("medido", "inferido", "incierto", "excluido") if k in geoms]
    if not nucleo:
        raise SystemExit("sin geometrías por categoría que dibujar")
    zona = unary_union(nucleo)
    x0, y0, x1, y1 = zona.buffer(MARGEN_M).bounds
    hojas = hojas_que_cubren(zona, carpeta_orto)
    if not hojas:
        raise SystemExit(f"sin ortofotos en {carpeta_orto} que cubran la vialidad")
    gsd = 0.0
    for f in hojas:  # GSD de la referencia (la más fina que cubre), tope 1 m
        with rasterio.open(f) as s:
            gsd = _gsd_m(s) if gsd == 0 else min(gsd, _gsd_m(s))
    gsd = min(max(gsd, 0.05), GSD_MAX_M)
    # eje principal del corredor = dimensión mayor; se parte en mosaicos <= MAX_PX
    todas = teselas((x0, y0, x1, y1), gsd)
    util = [t for t in todas if zona.intersects(box(t[0], t[1] - t[3] * gsd, t[0] + t[2] * gsd, t[1]))]
    archivos = []
    for n, t in enumerate(util, 1):
        nombre = f"mosaico_{n:02d}.png"
        dibujar_tesela(hojas, geoms, t, gsd).save(salida / nombre)
        archivos.append(nombre)
    m2 = vialidad.get("m2_por_categoria") or {}
    totales = {k: round(float(m2.get(k, geoms[k].area if k in geoms else 0.0)), 1) for k in COLORES}
    totales["excluido"] = round(float(geoms["excluido"].area), 1) if "excluido" in geoms else 0.0
    index = _html(vialidad.get("nombre_osm") or "vialidad", archivos, totales, gsd)
    (salida / "index.html").write_text(index, encoding="utf-8")
    return {"index": salida / "index.html", "mosaicos": len(archivos), "gsd_m": gsd, "totales": totales}


def _html(nombre: str, archivos: list[str], totales: dict, gsd: float) -> str:
    leyenda = "".join(
        f'<li><span style="background:rgb{c};padding:0 10px;border:1px solid #000">&nbsp;</span> '
        f"{k}: {totales[k]:,.1f} m²</li>"
        for k, c in COLORES.items()
    )
    imgs = "".join(
        f'<a href="{a}"><img src="{a}" style="width:360px;margin:4px;border:1px solid #444"></a>'
        for a in archivos
    )
    return (
        f'<!doctype html><html lang="es"><meta charset="utf-8"><title>QA visual {html.escape(nombre)}</title>'
        f"<body><h1>QA visual: {html.escape(nombre)}</h1>"
        f"<p><b>Advertencia:</b> {AVISO}.</p><ul>{leyenda}</ul>"
        f"<p>{len(archivos)} mosaico(s), GSD {gsd:.2f} m/px, UTM 32612. "
        "Medido rojo, inferido cian, incierto amarillo, excluido gris.</p>"
        f"<div>{imgs}</div></body></html>"
    )


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("vialidad")
    p.add_argument("--json", help="resultado JSON ya calculado (si no, se mide)")
    p.add_argument("--salida", help="directorio de salida (def. data/qa/<vialidad_normalizada>)")
    p.add_argument("--ortofotos", default=str(RAIZ / "data" / "ortofotos"))
    a = p.parse_args(argv)
    if a.json:
        res = json.loads(Path(a.json).read_text(encoding="utf-8"))
    else:
        from platinus import unificada

        res = unificada.medir_vialidad(a.vialidad)
    from platinus import names

    por_defecto = RAIZ / "data" / "qa" / names.normalize(a.vialidad).replace(" ", "_")
    salida = Path(a.salida) if a.salida else por_defecto
    r = generar(res["vialidades"][0], salida, Path(a.ortofotos))
    print(f"{r['index']} mosaicos={r['mosaicos']} gsd={r['gsd_m']:.2f} m {r['totales']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
