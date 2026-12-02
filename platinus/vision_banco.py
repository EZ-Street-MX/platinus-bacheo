"""Banco de visión 1 m: recortes reales 400x400 m, comparación de segmentadores y métricas sin verdad manual.

Uso: python -m platinus.vision_banco [--recortar] [--evaluar]. Datos en data/bench_vision/ (fuera de git).
Métricas: acuerdo (IoU asfalto) entre métodos, estabilidad en solapes de hojas contiguas, fracción de
no-asfalto por color (claro/rojizo/verde, criterio ABSOLUTO independiente de los métodos) dentro de lo marcado
asfalto, área incierta (clase 0 en corredor) y huecos pequeños (candidatos a vehículo/marca vial).
"""

from __future__ import annotations

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import from_origin
from rasterio.windows import Window
from shapely.geometry import LineString, box

from . import config, names
from .segmentacion import (
    ASFALTO,
    CONCRETO,
    DESCONOCIDO,
    VEGETACION,
    SegmentadorClasico,
    componentes_conectados,
)
from .vision_alt import gmm_lab, kmeans_lab

CALLES = [
    "Solidaridad",
    "Periférico Sur",
    "Quiroga",
    "Francisco Serna",
    "Benito Juárez",
    "Leandro P. Gaxiola",
]
LADO_M = 400
_T = Transformer.from_crs(4326, 32612, always_xy=True).transform
MAYORES = (
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "residential",
    "unclassified",
    "primary_link",
)


def _clasico(rgb, prior, gsd=1.0):
    s = SegmentadorClasico()
    s.gsd_m = gsd
    return s.clasificar(rgb, prior)[0]


METODOS = {
    "clasico": _clasico,
    "kmeans_lab": lambda r, p, g=1.0: kmeans_lab(r, p, g),
    "gmm_lab": lambda r, p, g=1.0: gmm_lab(r, p, g),
}


def hojas(dir_orto: Path | None = None) -> list[Path]:
    return sorted((dir_orto or config.DATA_DIR / "ortofotos").glob("*.tif"))


def _vias(bbox_utm, ruta_indice=None, nombre=None) -> list[LineString]:
    """Ejes OSM (UTM) dentro del bbox; `nombre` filtra por token distintivo."""
    ruta = ruta_indice or config.RUTA_INDICE
    tok = [w for w in names.normalize(nombre).split() if len(w) > 2] if nombre else None
    out = []
    with closing(sqlite3.connect(Path(ruta).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for tags, geom in db.execute("SELECT tags_json, geom_json FROM ways"):
            t = json.loads(tags)
            if t.get("highway") not in MAYORES:
                continue
            if tok and not all(w in names.normalize(t.get("name", "")) for w in tok):
                continue
            g = json.loads(geom)
            ln = (
                LineString(zip(*_T([p["lon"] for p in g], [p["lat"] for p in g]), strict=True))
                if len(g) > 1
                else None
            )
            if ln is not None and ln.intersects(box(*bbox_utm)):
                out.append(ln)
    return out


def _mascara(lineas, buf_m, transform, shape):
    if not lineas:
        return np.zeros(shape, np.uint8)
    geoms = [ln.buffer(buf_m) for ln in lineas]
    return rasterize(geoms, out_shape=shape, transform=transform, dtype="uint8")


def recortar(destino: Path, ruta_indice=None) -> list[dict]:
    """Centro de cada calle (medio de su vía más larga cubierta por una hoja) y guarda el recorte."""
    destino.mkdir(parents=True, exist_ok=True)
    hs = hojas()
    cob = {}
    for h in hs:
        with rasterio.open(h) as r:
            cob[h] = r.bounds
    res = []
    for nombre in CALLES:
        todas = _vias((480000, 3190000, 525000, 3245000), ruta_indice, nombre)
        # las más largas primero, con centro cubierto por una hoja con margen
        for ln in sorted(todas, key=lambda x: -x.length):
            c = ln.interpolate(0.5, normalized=True)
            hoja = next(
                (
                    h
                    for h, b in cob.items()
                    if b.left + 250 < c.x < b.right - 250 and b.bottom + 250 < c.y < b.top - 250
                ),
                None,
            )
            if hoja:
                break
        else:
            res.append({"calle": nombre, "error": "sin hoja"})
            continue
        x0, y1 = round(c.x) - LADO_M // 2, round(c.y) + LADO_M // 2
        with rasterio.open(hoja) as r:
            t = r.transform
            col, fila = int((x0 - t.c) / t.a), int((t.f - y1) / -t.e)
            rgb = r.read(window=Window(col, fila, LADO_M, LADO_M))
            tr = rasterio.windows.transform(Window(col, fila, LADO_M, LADO_M), t)
        slug = names.normalize(nombre).replace(" ", "_")
        with rasterio.open(
            destino / f"{slug}.tif",
            "w",
            driver="GTiff",
            count=3,
            dtype="uint8",
            width=LADO_M,
            height=LADO_M,
            crs="EPSG:32612",
            transform=tr,
            compress="deflate",
        ) as w:
            w.write(rgb)
        res.append({"calle": nombre, "hoja": hoja.stem, "centro_utm": [c.x, c.y], "archivo": f"{slug}.tif"})
    (destino / "indice.json").write_text(json.dumps(res, indent=1))
    return res


def _ventana_metricas(rgb_hwc, prior, corredor, gsd=1.0) -> tuple[dict, dict]:
    a = rgb_hwc.astype(np.float32) / 255.0
    mx = a.max(-1)
    s = np.maximum(a.sum(-1), 1e-6)
    exg = (2 * a[..., 1] - a[..., 0] - a[..., 2]) / s
    nodata = (rgb_hwc == 0).all(-1)
    cor = corredor.astype(bool) & ~nodata
    # referencia ABSOLUTA: mediana del eje en la ventana; no-asfalto = claro/rojizo/verde
    ref = prior.astype(bool) & ~nodata
    vref, rbref = (np.median(mx[ref]), np.median((a[..., 0] - a[..., 2])[ref])) if ref.any() else (0.3, 0.0)
    no_asf = (mx > vref + 0.15) | ((a[..., 0] - a[..., 2]) > rbref + 0.05) | (exg > 0.06)
    masks, met = {}, {}
    for n, f in METODOS.items():
        c = f(rgb_hwc, prior, gsd)
        masks[n] = c
        asf = (c == ASFALTO) & cor
        huecos = ~asf & cor
        etiq, k = componentes_conectados(huecos)
        tam = np.bincount(etiq.ravel(), minlength=k + 1)[1:] if k else np.array([])
        met[n] = {
            "asfalto_px": int(asf.sum()),
            "no_asfalto_dentro": float((no_asf & asf).sum() / max(asf.sum(), 1)),
            "incierto": float(((c == DESCONOCIDO) & cor).sum() / max(cor.sum(), 1)),
            "concreto": float(((c == CONCRETO) & cor).sum() / max(cor.sum(), 1)),
            "vegetacion": float(((c == VEGETACION) & cor).sum() / max(cor.sum(), 1)),
            "huecos_pequenos": int(((tam >= 2) & (tam <= 40)).sum()),
        }
    return masks, met


def _iou(a, b, cor):
    u = ((a | b) & cor).sum()
    return float(((a & b) & cor).sum() / u) if u else float("nan")


def evaluar_recortes(destino: Path, ruta_indice=None) -> list[dict]:
    out = []
    for e in json.loads((destino / "indice.json").read_text()):
        if "archivo" not in e:
            continue
        with rasterio.open(destino / e["archivo"]) as r:
            rgb, tr = np.moveaxis(r.read(), 0, -1), r.transform
            b = r.bounds
        lineas = _vias(tuple(b), ruta_indice, e["calle"])
        prior = _mascara(lineas, 4.0, tr, rgb.shape[:2])
        cor = _mascara(lineas, 18.0, tr, rgb.shape[:2])
        masks, met = _ventana_metricas(rgb, prior, cor)
        ns = list(masks)
        acuerdo = {
            f"{x}~{y}": _iou(masks[x] == ASFALTO, masks[y] == ASFALTO, cor.astype(bool))
            for i, x in enumerate(ns)
            for y in ns[i + 1 :]
        }
        out.append(
            {"calle": e["calle"], "metricas": met, "iou_asfalto": acuerdo, "corredor_px": int(cor.sum())}
        )
    return out


def evaluar_estabilidad(max_ventanas: int = 8, ruta_indice=None) -> list[dict]:
    """Mismo terreno en el solape de dos hojas contiguas: IoU de asfalto por método (ventana ~400 m)."""
    hs = hojas()
    abiertas = {h: rasterio.open(h) for h in hs}
    res = []
    try:
        for i, h1 in enumerate(hs):
            for h2 in hs[i + 1 :]:
                b1, b2 = abiertas[h1].bounds, abiertas[h2].bounds
                x0, x1, y0, y1 = (
                    max(b1.left, b2.left),
                    min(b1.right, b2.right),
                    max(b1.bottom, b2.bottom),
                    min(b1.top, b2.top),
                )
                if x1 - x0 < 30 or y1 - y0 < 30 or (x1 - x0 > 600 and y1 - y0 > 600):
                    continue
                # ventana a lo largo del solape (400 x lo que haya), buscando la que más vías cruce
                x0, y0 = int(np.ceil(x0)), int(np.ceil(y0))
                ancho, alto = int(x1 - x0), int(y1 - y0)
                sx = range(x0, x0 + max(ancho - LADO_M, 0) + 1, 400) if ancho > alto else [x0]
                sy = range(y0, y0 + max(alto - LADO_M, 0) + 1, 400) if alto >= ancho else [y0]
                for wx in sx:
                    for wy in sy:
                        w_, h_ = min(ancho, LADO_M), min(alto, LADO_M)
                        lineas = _vias((wx, wy, wx + w_, wy + h_), ruta_indice)
                        tr = from_origin(wx, wy + h_, 1.0, 1.0)
                        prior = _mascara(lineas, 4.0, tr, (h_, w_))
                        if prior.sum() < 800:
                            continue
                        cor = _mascara(lineas, 18.0, tr, (h_, w_)).astype(bool)
                        ms = []
                        for h in (h1, h2):
                            r = abiertas[h]
                            col, fila = (
                                int(round((wx - r.transform.c) / r.transform.a)),
                                int(round((r.transform.f - (wy + h_)) / -r.transform.e)),
                            )
                            ms.append(np.moveaxis(r.read(window=Window(col, fila, w_, h_)), 0, -1))
                        if (ms[0] == 0).all(-1).mean() > 0.2 or (ms[1] == 0).all(-1).mean() > 0.2:
                            continue
                        iou = {}
                        for n, f in METODOS.items():
                            ca, cb = f(ms[0], prior, 1.0), f(ms[1], prior, 1.0)
                            iou[n] = _iou(ca == ASFALTO, cb == ASFALTO, cor)
                        res.append(
                            {
                                "hojas": [h1.stem[:8], h2.stem[:8]],
                                "origen": [wx, wy],
                                "iou": iou,
                                "corredor_px": int(cor.sum()),
                            }
                        )
                        if len(res) >= max_ventanas:
                            return res
    finally:
        for r in abiertas.values():
            r.close()
    return res


def main(argv=None) -> int:
    a = sys.argv[1:] if argv is None else argv
    dest = config.DATA_DIR / "bench_vision"
    if "--recortar" in a:
        print(json.dumps(recortar(dest))[:1500])
    if "--evaluar" in a:
        r = {"recortes": evaluar_recortes(dest), "estabilidad": evaluar_estabilidad()}
        (dest / "resultados.json").write_text(json.dumps(r, indent=1))
        print("ok", dest / "resultados.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
