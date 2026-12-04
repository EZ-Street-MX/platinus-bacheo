"""Expansión urbana a escala ciudad (S2 2017 -> 2025) y estimado reciente de los tramos OSM que caen en ella.

Uso: python scripts/expansion_ciudad.py [--z 3.0] [--solo-zona] [--periodo 2017_2025|2010_2017]
(2010_2017 requiere scripts/landsat_compuestos.py; salidas con sufijo _2010_2017)
Entradas: compuestos data/sentinel2/compuesto_{antes,ahora}_*.npz (scripts/cambio_sentinel2.py), índice OSM
(PLATINUS_INDICE_OSM), capa de cambio por vía data/resultados/sentinel2 (validación), MGN 2020 (opcional).
Salidas: data/resultados/reciente_ciudad/{zona_expansion.geojson,celda_<ix>_<iy>.geojson},
docs/evaluacion/expansion_ciudad.csv y _resumen.json. Estimado, NUNCA se suma a "medido".
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from pyproj import Transformer
from shapely.geometry import LineString, mapping, shape
from shapely.ops import transform as stransform

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ)]

from platinus import config  # noqa: E402
from platinus.expansion import en_mascara, tramos_en_zona, zona_expansion  # noqa: E402
from platinus.vias_nuevas import AnchoS2, ddv_tramo, estimar, m2_intervalo  # noqa: E402

T_UTM = Transformer.from_crs(4326, 32612, always_xy=True).transform
T_LL = Transformer.from_crs(32612, 4326, always_xy=True).transform
RES = config.DATA_DIR / "resultados"
SAL = RES / "reciente_ciudad"
VEHICULARES = {
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "unclassified",
    "residential",
    "living_street",
    "service",
    "motorway_link",
    "trunk_link",
    "primary_link",
    "secondary_link",
    "tertiary_link",
}
DOBLE_SENTIDO = {"motorway", "trunk", "primary", "secondary", "tertiary"}
CELDA_M = 5000.0


def cargar_cubos():
    def uno(nombre):
        ruta = sorted(glob.glob(str(config.DATA_DIR / "sentinel2" / f"compuesto_{nombre}_*.npz")))[-1]
        x0, y1 = (float(v) for v in re.search(rf"{nombre}_(\d+)_(\d+)_", ruta).groups())
        z = np.load(ruta)
        c = np.stack([z[b] for b in ("B02", "B03", "B04", "B08", "B11")]).astype("float32")
        return (c / 10000.0 if np.nanmax(c) > 2 else c), x0, y1

    a, xa, ya = uno("antes")
    b, xb, yb = uno("ahora")
    assert (xa, ya) == (xb, yb) and a.shape == b.shape, "compuestos con rejillas distintas"
    return a, b, xa, ya


def vias_osm(bbox_utm):
    """[(id, nombre, highway, oneway, LineString UTM)] vehiculares (con y sin nombre) dentro de la rejilla."""
    c = sqlite3.connect(str(config.RUTA_INDICE))
    out = []
    for i, nom, tj, gj in c.execute("select id,name,tags_json,geom_json from ways"):
        t = json.loads(tj)
        if t.get("highway") not in VEHICULARES or t.get("area") == "yes":
            continue
        pts = [T_UTM(p["lon"], p["lat"]) for p in json.loads(gj)]
        if len(pts) < 2:
            continue
        ln = LineString(pts)
        x0, y0, x1, y1 = bbox_utm
        b = ln.bounds
        if b[2] < x0 or b[0] > x1 or b[3] < y0 or b[1] > y1:
            continue
        out.append((i, nom or "", t["highway"], t.get("oneway") == "yes", ln))
    return out


def validar(mask, x0, y1):
    """Recall/FP frente a la capa de cambio por vía (cambio_sentinel2): punto medio de cada tramo de 50 m."""
    cnt = defaultdict(lambda: [0, 0])
    for f in glob.glob(str(RES / "sentinel2" / "*.geojson")):
        for ft in json.loads(Path(f).read_text())["features"]:
            g = stransform(T_UTM, shape(ft["geometry"]))
            p = g.interpolate(0.5, normalized=True)
            k = ft["properties"].get("clase")
            cnt[k][0] += 1
            cnt[k][1] += int(en_mascara([p.x], [p.y], mask, x0, y1)[0])
    return {k: {"n": n, "en_zona": e, "frac": round(e / n, 3) if n else None} for k, (n, e) in cnt.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--z", type=float, default=3.0)
    ap.add_argument("--solo-zona", action="store_true")
    ap.add_argument("--periodo", choices=("2017_2025", "2010_2017"), default="2017_2025")
    a = ap.parse_args()
    global SAL
    suf = "" if a.periodo == "2017_2025" else "_2010_2017"
    SAL = RES / f"reciente_ciudad{suf}"
    antes, ahora, x0, y1 = cargar_cubos()
    h, w = antes.shape[1:]
    bbox = (x0, y1 - h * 10, x0 + w * 10, y1)
    if a.periodo == "2010_2017":
        # Landsat 5 (2010) -> Landsat 8 (2017) a 30 m, misma metodología; ventana 150 m = 5 px, 2 ha = 22 px
        cl = [
            np.load(sorted(glob.glob(str(config.DATA_DIR / "landsat" / f"compuesto_{n}_*.npz")))[-1])
            for n in ("l5_2010", "l8_2017")
        ]
        l5, l8 = (np.stack([z[b] for b in ("B02", "B03", "B04", "B08", "B11")]) for z in cl)
        m30 = zona_expansion(l5, l8, z_min=a.z, ventana_px=5, area_min_px=22)
        mask = np.kron(m30, np.ones((3, 3), bool))
        mask = np.pad(mask, ((0, max(0, h - mask.shape[0])), (0, max(0, w - mask.shape[1]))))[:h, :w]
        ahora = antes  # ancho S2 sobre el compuesto 2017 (el estimado describe la calzada a 2017)
    else:
        mask = zona_expansion(antes, ahora, z_min=a.z)
    val = validar(mask, x0, y1)
    print(
        "zona km2:",
        round(mask.sum() * 100 / 1e6, 2),
        "de",
        round(h * w * 100 / 1e6, 1),
        "| validación:",
        val,
        flush=True,
    )
    SAL.mkdir(parents=True, exist_ok=True)
    import rasterio.features as rf
    from rasterio.transform import Affine

    polys = [
        {"type": "Feature", "geometry": mapping(stransform(T_LL, shape(g).simplify(10))), "properties": {}}
        for g, v in rf.shapes(mask.astype("uint8"), mask=mask, transform=Affine(10, 0, x0, 0, -10, y1))
        if v == 1
    ]
    (SAL / "zona_expansion.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": polys}))
    if a.solo_zona:
        return
    vias = vias_osm(bbox)
    km_red = sum(v[4].length for v in vias) / 1000
    # endmiembros como en vias_nuevas (ejes OSM largos y principales)
    from scripts.vias_nuevas import endmiembros

    ejes = [v[4] for v in vias if v[2] in DOBLE_SENTIDO and v[4].length > 100][:600]
    s2 = AnchoS2(ahora, x0, y1, endmiembros(ahora, x0, y1, ejes), 10.0)
    try:
        from scripts.vias_nuevas import cargar_mgn

        mgn = cargar_mgn()
    except Exception as e:  # sin MGN: solo se omite la cota
        print("sin MGN:", e)
        mgn = None
    celdas, filas = defaultdict(list), []
    km_red_en = 0.0
    for i, nom, hw, uno, ln in vias:
        for tr, frac, en in tramos_en_zona(ln, mask, x0, y1):
            km_red_en += tr.length / 1000 if en else 0
            if not en or tr.length < 5:
                continue
            sentido = "uno" if (uno and hw in DOBLE_SENTIDO) else "ambos"
            m = s2.ancho(tr)
            dd = ddv_tramo(tr, *mgn) if mgn else None
            est = estimar(sentido, None, m, dd, "posible_obra_nueva", "via_no_visible")
            iv = m2_intervalo(est, tr.length) if est else {}
            c = tr.centroid
            cel = f"celda_{int((c.x - x0) // CELDA_M)}_{int((y1 - c.y) // CELDA_M)}"
            props = {
                "way_id": i,
                "nombre": nom,
                "highway": hw,
                "largo_m": round(tr.length, 1),
                "frac_en_zona": round(frac, 2),
                "sentido": sentido,
                **est,
                **{k: v for k, v in iv.items()},
                "nota": f"Estimado reciente, expansión {a.periodo} (no medición 2010); no se suma a medido",
            }
            celdas[cel].append(
                {"type": "Feature", "geometry": mapping(stransform(T_LL, tr)), "properties": props}
            )
            filas.append((hw, tr.length, est, iv))
    for cel, fs in celdas.items():
        (SAL / f"{cel}.geojson").write_text(
            json.dumps({"type": "FeatureCollection", "features": fs}, ensure_ascii=False)
        )
    por = defaultdict(
        lambda: dict(n=0, km=0.0, km_sin_ev=0.0, km_solo_cota=0.0, mn=0.0, est=0.0, mx=0.0, cota=0.0, aw=[])
    )
    for hw, L, est, iv in filas:
        q = por[hw]
        q["n"] += 1
        q["km"] += L / 1000
        if not est or est.get("estado") == "sin_evidencia_calzada":
            q["km_sin_ev"] += L / 1000
        elif iv.get("area_m2") is None:
            q["km_solo_cota"] += L / 1000
            q["cota"] += iv["area_max_m2"]
        else:
            q["mn"] += iv["area_min_m2"]
            q["est"] += iv["area_m2"]
            q["mx"] += iv["area_max_m2"]
    cab = [
        "clase_highway",
        "n_tramos",
        "km",
        "km_sin_evidencia",
        "km_solo_cota",
        "m2_min",
        "m2_est",
        "m2_max",
        "m2_solo_cota_max",
    ]
    with Path(f"docs/evaluacion/expansion_ciudad{suf}.csv").open("w", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(cab)
        for hw, q in sorted(por.items(), key=lambda kv: -kv[1]["km"]):
            wr.writerow(
                [
                    hw,
                    q["n"],
                    round(q["km"], 2),
                    round(q["km_sin_ev"], 2),
                    round(q["km_solo_cota"], 2),
                    round(q["mn"]),
                    round(q["est"]),
                    round(q["mx"]),
                    round(q["cota"]),
                ]
            )
        tot = [
            sum(q[k] for q in por.values())
            for k in ("n", "km", "km_sin_ev", "km_solo_cota", "mn", "est", "mx", "cota")
        ]
        wr.writerow(["TOTAL", tot[0], *(round(t, 2) for t in tot[1:4]), *(round(t) for t in tot[4:])])
    resumen = {
        "z_min": a.z,
        "zona_km2": round(float(mask.sum()) * 100 / 1e6, 2),
        "rejilla_km2": round(h * w * 100 / 1e6, 1),
        "km_red_vehicular_en_rejilla": round(km_red, 1),
        "km_en_zona": round(km_red_en, 1),
        "pct_red": round(100 * km_red_en / km_red, 2),
        "m2": {"min": round(tot[4]), "est": round(tot[5]), "max": round(tot[6])},
        "m2_solo_cota_max": round(tot[7]),
        "validacion_vs_cambio_sentinel2": val,
        "celdas": len(celdas),
    }
    Path(f"docs/evaluacion/expansion_ciudad{suf}_resumen.json").write_text(
        json.dumps(resumen, ensure_ascii=False, indent=1)
    )
    print(json.dumps(resumen, ensure_ascii=False))


if __name__ == "__main__":
    main()
