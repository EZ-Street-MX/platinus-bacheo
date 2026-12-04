# ruff: noqa: E501
"""Tramos de validación de ÁREA para trazar con el polígono de la regla de Google Earth Pro (skill medir-google-earth).

Un tramo aleatorio de LARGO_M por vía (las vías con resultado v8), lejos de los extremos. Cada tramo queda acotado por
dos cortes perpendiculares al eje OSM; el área de referencia es el asfalto de TODAS las calzadas entre los cortes
(sin camellones, banquetas ni concreto). La partición AJUSTE/PRUEBA por vía se congela antes de medir. area_v8_m2 va
solo en ge_tramos.csv, NO en el KML ni en la hoja de captura (medición ciega).
Uso: python scripts/tramos_google_earth.py [--largo 250] [--semilla 20261204]
Salidas: docs/evaluacion/ge_tramos.csv, ge_tramos_captura.csv, ge_tramos.kml.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from pathlib import Path

import numpy as np
from shapely.geometry import LineString, Polygon
from shapely.ops import substring

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "scripts"))
from puntos_google_earth import A_GEO, poligono  # noqa: E402

from platinus import config, corridor  # noqa: E402

BORDE_M, MEDIO_CORTE_M = 60.0, 70.0
CAPTURA = ["id", "via", "lat_ini", "lon_ini", "lat_fin", "lon_fin", "largo_m", "area_medida_m2", "fecha_imagen", "dudoso_si_no", "nota"]


def corte(ln: LineString, d: float) -> tuple[np.ndarray, np.ndarray]:
    """Punto del eje en d y normal unitaria."""
    p, q = ln.interpolate(max(d - 1, 0)), ln.interpolate(min(d + 1, ln.length))
    u = np.array([q.x - p.x, q.y - p.y])
    n = np.array([-u[1], u[0]]) / np.linalg.norm(u)
    c = ln.interpolate(d)
    return np.array([c.x, c.y]), n


def losa(ln: LineString, d0: float, d1: float) -> Polygon:
    """Franja entre dos cortes perpendiculares (±MEDIO_CORTE_M), siguiendo el eje."""
    eje = substring(ln, d0, d1)
    izq = eje.offset_curve(MEDIO_CORTE_M)
    der = eje.offset_curve(-MEDIO_CORTE_M)
    return Polygon(list(izq.coords) + list(der.coords)[::-1]).buffer(0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--largo", type=float, default=250.0)
    ap.add_argument("--semilla", type=int, default=20261204)
    a = ap.parse_args()
    rnd = random.Random(a.semilla)
    filas, kml = [], []
    for pj in sorted((config.DATA_DIR / "resultados" / "v8").glob("*.json")):
        meta = pj.with_suffix(".meta")
        if not meta.exists():
            continue
        nombre = json.loads(meta.read_text()).get("nombre", pj.stem)
        pol = poligono(json.loads(pj.read_text())["vialidades"][0])
        try:
            corr = corridor.identificar(nombre)
        except Exception as exc:  # noqa: BLE001
            print("sin corredor", nombre, str(exc)[:50])
            continue
        lineas = [LineString(v.xy) for v in corr.vias if len(v.xy) >= 2]
        lineas = [ln for ln in lineas if ln.length >= a.largo + 2 * BORDE_M]
        if pol is None or not lineas:
            print("sin tramo", nombre)
            continue
        ln = max(lineas, key=lambda x: x.length)  # eje más largo: evita enlaces y gazas
        d0 = rnd.uniform(BORDE_M, ln.length - BORDE_M - a.largo)
        d1 = d0 + a.largo
        area = pol.intersection(losa(ln, d0, d1)).area
        (x0, y0), n0 = corte(ln, d0)
        (x1, y1), n1 = corte(ln, d1)
        lon0, lat0 = A_GEO.transform(x0, y0)
        lon1, lat1 = A_GEO.transform(x1, y1)
        filas.append({"via": nombre, "lat_ini": round(lat0, 6), "lon_ini": round(lon0, 6), "lat_fin": round(lat1, 6),
                      "lon_fin": round(lon1, 6), "largo_m": a.largo, "area_v8_m2": round(area, 1)})
        cortes = []
        for (x, y), n in (((x0, y0), n0), ((x1, y1), n1)):
            ext = [A_GEO.transform(x + s * n[0] * MEDIO_CORTE_M, y + s * n[1] * MEDIO_CORTE_M) for s in (-1, 1)]
            cortes.append(" ".join(f"{lo:.6f},{la:.6f},0" for lo, la in ext))
        eje = substring(ln, d0, d1)
        kml.append((nombre, " ".join(f"{lo:.6f},{la:.6f},0" for lo, la in (A_GEO.transform(x, y) for x, y in eje.coords)), cortes))
    vias = [f["via"] for f in filas]
    orden = vias[:]
    rnd.shuffle(orden)
    part = {v: ("AJUSTE" if i % 2 == 0 else "PRUEBA") for i, v in enumerate(orden)}
    ev = RAIZ / "docs" / "evaluacion"
    for i, f in enumerate(filas, 1):
        f["id"] = f"GT{i:02d}"
        f["particion"] = part[f["via"]]
    with (ev / "ge_tramos.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["id", "via", "lat_ini", "lon_ini", "lat_fin", "lon_fin", "largo_m", "particion", "area_v8_m2"])
        w.writeheader()
        w.writerows(filas)
    with (ev / "ge_tramos_captura.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(CAPTURA)
        w.writerows([[f["id"], f["via"], f["lat_ini"], f["lon_ini"], f["lat_fin"], f["lon_fin"], f["largo_m"], "", "", "", ""] for f in filas])
    pm = []
    for f, (nombre, eje, cortes) in zip(filas, kml, strict=True):
        pm.append(f"<Folder><name>{f['id']}</name><description>{nombre}</description>"
                  f"<Placemark><name>{f['id']} eje</name><styleUrl>#eje</styleUrl><LineString><coordinates>{eje}</coordinates></LineString></Placemark>"
                  + "".join(f"<Placemark><name>{f['id']} {k}</name><styleUrl>#corte</styleUrl><LineString><coordinates>{c}</coordinates></LineString></Placemark>"
                            for k, c in zip(("inicio", "fin"), cortes, strict=True))
                  + "</Folder>")
    estilos = ('<Style id="eje"><LineStyle><color>ff00ffff</color><width>1</width></LineStyle></Style>'
               '<Style id="corte"><LineStyle><color>ff0000ff</color><width>2</width></LineStyle></Style>')
    (ev / "ge_tramos.kml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2">'
                                      f"<Document><name>PLATINUS tramos de área</name>{estilos}\n" + "\n".join(pm) + "\n</Document></kml>\n",
                                      encoding="utf-8")
    print(f"{len(filas)} tramos de {a.largo:.0f} m; AJUSTE {sum(p == 'AJUSTE' for p in part.values())}")


if __name__ == "__main__":
    main()
