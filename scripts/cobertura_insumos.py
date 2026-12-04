# ruff: noqa: E501
"""Cobertura de insumos INEGI (ortofoto 1 m y MDS/MDT 1.5 m) sobre la red OSM vehicular de la mancha urbana.

Uso: PLATINUS_DATA_DIR=<data> python scripts/cobertura_insumos.py [--puntos-catalogo]
Solo lee data/; escribe docs/evaluacion/cobertura_insumos.csv (una fila por vía).
Huella = extensión del raster (puede incluir collar sin datos): la cobertura es cota superior.
`estado_ortofoto`: ok | falta_descargar (el catálogo INEGI sí tiene hoja) | sin_imagen (el catálogo no tiene
ortofoto color 1 m); en los dos últimos casos la vía NO puede reportarse como medida.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import sqlite3
from pathlib import Path

import rasterio
from pyproj import Transformer
from shapely.geometry import LineString, box
from shapely.ops import unary_union

from platinus import config

DOCS = Path(__file__).resolve().parent.parent / "docs" / "evaluacion"
UTM = config.CRS_CALCULO


def huellas(patron: str) -> list:
    out = []
    for f in sorted(glob.glob(patron)):
        with rasterio.open(f) as r:
            b = r.bounds
            if r.crs.to_epsg() != 32612:
                t = Transformer.from_crs(r.crs, UTM, always_xy=True)
                (x0, y0), (x1, y1) = t.transform(b.left, b.bottom), t.transform(b.right, b.top)
                out.append(box(x0, y0, x1, y1))
            else:
                out.append(box(b.left, b.bottom, b.right, b.top))
    return out


def vias() -> list[dict]:
    con = sqlite3.connect(config.DATA_DIR / "indice_hermosillo.sqlite")
    t = Transformer.from_crs("EPSG:4326", UTM, always_xy=True)
    res = []
    for wid, name, tags, geom in con.execute("select id,name,tags_json,geom_json from ways"):
        hw = json.loads(tags).get("highway")
        pts = json.loads(geom)
        if hw == "track" or len(pts) < 2:
            continue
        xy = [t.transform(p["lon"], p["lat"]) for p in pts]
        res.append({"way_id": wid, "nombre": name or "", "highway": hw, "ln": LineString(xy)})
    return res


def calcular(d: Path) -> list[dict]:
    orto = unary_union(huellas(str(d / "ortofotos" / "*.tif")))
    mds = unary_union(huellas(str(d / "mds" / "superficie_*.tif")))
    mdt = unary_union(huellas(str(d / "mds" / "terreno_*.tif")))
    mds_ok = mds.intersection(mdt)
    filas = []
    for v in vias():
        ln, L = v["ln"], v["ln"].length
        lo, lm = ln.intersection(orto).length, ln.intersection(mds_ok).length
        c = ln.interpolate(0.5, normalized=True)
        pts = {}
        for k, cub in (("orto", orto), ("mds", mds_ok)):
            res = ln.difference(cub)
            pts[k] = [] if res.is_empty else [g.interpolate(x) for g in getattr(res, "geoms", [res])
                                              for x in list(range(0, int(g.length), 1500)) + [g.length]]
        filas.append({"way_id": v["way_id"], "nombre": v["nombre"], "highway": v["highway"],
                      "longitud_m": round(L, 1), "cob_ortofoto_m": round(lo, 1), "cob_mds_m": round(lm, 1),
                      "sin_ortofoto_m": round(L - lo, 1), "sin_mds_m": round(L - lm, 1),
                      "x_utm": round(c.x), "y_utm": round(c.y), "pts": pts})
    return filas


def puntos_geo(filas: list[dict], clave: str) -> list[tuple[float, float]]:
    t = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True)
    return sorted({(round(x, 2), round(y, 2)) for f in filas for p in f["pts"][clave]
                   for x, y in [t.transform(p.x, p.y)]})


def descargar(filas: list[dict]) -> None:
    """Registra las hojas de ortofoto color 1 m y baja MDS/MDT que el catálogo INEGI da para las zonas sin cobertura."""
    import tempfile

    from platinus import fuente_inegi, fuente_mds
    from platinus import vigia_imagenes as v

    http = v.Http()
    for c in fuente_inegi.buscar_inegi(http, puntos_geo(filas, "orto")):
        if c["clase"] != "medicion" or v._evaluar(c) or v.registrada(c["origen_id"]):
            continue
        destino = v._dir_ortos()
        destino.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(dir=destino) as tmp:
                v.registrar(fuente_inegi.preparar(http, c, Path(tmp) / "imagen.tif"), c)
            print("orto", c["hoja"], "registrada", flush=True)
        except Exception as exc:  # noqa: BLE001
            print("ERROR orto", c["hoja"], str(exc)[:150], flush=True)
    for c in fuente_mds.buscar_mds(http, puntos_geo(filas, "mds")):
        try:
            print(c["tipo"], c["hoja"], fuente_mds.descargar(http, c).stat().st_size >> 20, "MB", flush=True)
        except Exception as exc:  # noqa: BLE001
            print("ERROR mds", c["tipo"], c["hoja"], str(exc)[:150], flush=True)


def escribir(filas: list[dict], sin_imagen: set[int], ruta: Path) -> None:
    campos = ["way_id", "nombre", "highway", "longitud_m", "cob_ortofoto_m", "cob_mds_m", "sin_ortofoto_m",
              "sin_mds_m", "estado_ortofoto"]
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with open(ruta, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, campos, extrasaction="ignore")
        w.writeheader()
        for f in filas:
            f["estado_ortofoto"] = ("ok" if f["sin_ortofoto_m"] <= 1 else
                                    "sin_imagen" if f["way_id"] in sin_imagen else "falta_descargar")
            w.writerow(f)


def resumen(filas: list[dict]) -> str:
    T = sum(f["longitud_m"] for f in filas) / 1000
    so = sum(f["sin_ortofoto_m"] for f in filas) / 1000
    sm = sum(f["sin_mds_m"] for f in filas) / 1000
    return (f"vías {len(filas)}; red {T:.1f} km; sin ortofoto {so:.1f} km ({100*so/T:.1f} %); "
            f"sin MDS+MDT {sm:.1f} km ({100*sm/T:.1f} %)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--salida", default=str(DOCS / "cobertura_insumos.csv"))
    ap.add_argument("--sin-imagen", help="JSON con way_id sin ortofoto en catálogo")
    ap.add_argument("--descargar", action="store_true", help="baja las hojas faltantes y recalcula")
    a = ap.parse_args()
    filas = calcular(config.DATA_DIR)
    print(resumen(filas))
    if a.descargar:
        descargar(filas)
        filas = calcular(config.DATA_DIR)
        print("tras descarga:", resumen(filas))
    sin = set(json.loads(Path(a.sin_imagen).read_text())) if a.sin_imagen else set()
    escribir(filas, sin, Path(a.salida))


if __name__ == "__main__":
    main()
