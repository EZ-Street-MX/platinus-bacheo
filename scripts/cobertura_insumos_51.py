# ruff: noqa: E501
"""Cobertura de ortofoto INEGI 2010 y MDS/MDT 1.5 m para las 51 vías prioritarias (docs/evaluacion/colosio_componentes_51.csv).
Uso: PLATINUS_DATA_DIR=<data> python scripts/cobertura_insumos_51.py [--descargar]
Solo lee data/resultados; con --descargar baja hojas INEGI faltantes (ortofoto color 1 m y MDS/MDT) y recalcula.
Vía sin ortofoto tras la descarga -> `sin_imagen`: solo puede reportarse como estimado con incertidumbre, nunca medido."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from pyproj import Transformer
from shapely.geometry import LineString
from shapely.ops import unary_union

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cobertura_insumos import UTM, huellas, puntos_geo  # noqa: E402

from platinus import config, corridor  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
LISTA = config.DATA_DIR.parent / "docs" / "evaluacion" / "colosio_componentes_51.csv"
SALIDA = RAIZ / "docs" / "evaluacion" / "cobertura_insumos_51.csv"


def nombres() -> list[tuple[str, str]]:
    res = []
    for r in csv.DictReader(open(LISTA, encoding="utf-8")):
        slug = r["via"]
        for ver in ("v7", "v6", "nuevo", "anterior"):
            m = config.DATA_DIR / "resultados" / ver / f"{slug}.meta"
            if m.exists():
                res.append((slug, json.loads(m.read_text())["nombre"]))
                break
        else:
            res.append((slug, slug.replace("-", " ")))
    return res


def lineas() -> dict[str, tuple[str, list]]:
    out = {}
    for slug, nombre in nombres():
        try:
            c = corridor.identificar(nombre)
            out[slug] = (nombre, [LineString(v.xy) for v in c.vias if len(v.xy) >= 2])
        except Exception as exc:  # noqa: BLE001
            print("sin eje", slug, str(exc)[:80])
            out[slug] = (nombre, [])
    return out


def calcular(ejes: dict) -> list[dict]:
    d = config.DATA_DIR
    orto = unary_union(huellas(str(d / "ortofotos" / "*.tif")))
    mds_ok = unary_union(huellas(str(d / "mds" / "superficie_*.tif"))).intersection(
        unary_union(huellas(str(d / "mds" / "terreno_*.tif"))))
    t = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True)
    filas = []
    for slug, (nombre, lns) in ejes.items():
        L = sum(x.length for x in lns)
        f = {"via": slug, "nombre": nombre, "longitud_m": round(L), "pts": {}}
        for k, cub in (("ortofoto", orto), ("mds", mds_ok)):
            falta = [x.difference(cub) for x in lns]
            gs = [g for r in falta if not r.is_empty for g in getattr(r, "geoms", [r]) if g.length > 5]
            m = sum(g.length for g in gs)
            f[f"sin_{k}_m"] = round(m)
            f[f"cob_{k}_pct"] = round(100 * (1 - m / L), 1) if L else ""
            f[f"tramos_sin_{k}"] = len(gs)
            f["pts"][k] = [g.interpolate(x) for g in gs for x in list(range(0, int(g.length), 1500)) + [g.length]]
            f[f"ejemplo_{k}"] = " | ".join("%.4f,%.4f" % t.transform(*g.interpolate(0.5, normalized=True).coords[0])[::-1]  # noqa: UP031
                                          for g in gs[:3])
        filas.append(f)
    return filas


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--descargar", action="store_true")
    ap.add_argument("--salida", default=str(SALIDA))
    a = ap.parse_args()
    filas = calcular(lineas())
    pre = {f["via"]: (f["sin_ortofoto_m"], f["sin_mds_m"]) for f in filas}
    if a.descargar:
        import tempfile

        from platinus import fuente_inegi, fuente_mds
        from platinus import vigia_imagenes as v

        http = v.Http()
        for c in fuente_mds.buscar_mds(http, puntos_geo(filas, "mds")):
            try:
                print(c["tipo"], c["hoja"], fuente_mds.descargar(http, c).stat().st_size >> 20, "MB", flush=True)
            except Exception as exc:  # noqa: BLE001
                print("ERROR mds", c["tipo"], c["hoja"], str(exc)[:150], flush=True)
        for c in fuente_inegi.buscar_inegi(http, puntos_geo(filas, "ortofoto")):
            if c["clase"] != "medicion" or v._evaluar(c) or v.registrada(c["origen_id"]):
                continue
            try:
                dest = v._dir_ortos()
                dest.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(dir=dest) as tmp:
                    v.registrar(fuente_inegi.preparar(http, c, Path(tmp) / "imagen.tif"), c)
                print("orto", c["hoja"], "registrada", flush=True)
            except Exception as exc:  # noqa: BLE001
                print("ERROR orto", c["hoja"], str(exc)[:150], flush=True)
        filas = calcular(lineas())
    campos = ["via", "nombre", "longitud_m", "cob_ortofoto_pct", "sin_ortofoto_m", "tramos_sin_ortofoto",
              "cob_mds_pct", "sin_mds_m", "tramos_sin_mds", "estado_ortofoto", "estado_mds",
              "ejemplo_ortofoto", "ejemplo_mds"]
    with open(a.salida, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, campos, extrasaction="ignore")
        w.writeheader()
        for f in filas:
            f["estado_ortofoto"] = "ok" if f["sin_ortofoto_m"] == 0 else "sin_imagen"
            f["estado_mds"] = "ok" if f["sin_mds_m"] == 0 else "sin_mds"
            w.writerow(f)
    print("antes (sin orto m, sin mds m):", {k: v for k, v in pre.items() if any(v)})
    print("después:", {f["via"]: (f["sin_ortofoto_m"], f["sin_mds_m"]) for f in filas if f["sin_ortofoto_m"] or f["sin_mds_m"]})


if __name__ == "__main__":
    main()
