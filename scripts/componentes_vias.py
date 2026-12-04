"""Descompone la geometria v7 por via: asfalto dentro/fuera de la calzada nominal OSM, bocacalles, accesos.

Uso: PLATINUS_DATA_DIR=... python scripts/componentes_vias.py (ver docs/research/colosio-licitacion.md)."""

from __future__ import annotations

import csv
import glob
import json
import os
import sqlite3
import sys
import warnings

warnings.filterwarnings("ignore")
sys.path[:0] = [
    os.path.dirname(os.path.abspath(__file__)),
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
]
import licitaciones_cruce as L  # noqa: E402
from shapely import STRtree  # noqa: E402
from shapely.geometry import LineString  # noqa: E402
from shapely.ops import transform, unary_union  # noqa: E402

db = sqlite3.connect("file:/home/user/platinus-bacheo/data/indice_hermosillo.sqlite?mode=ro", uri=True)
meta, lines = [], []
for wid, tags, geom in db.execute("select id,tags_json,geom_json from ways"):
    t = json.loads(tags)
    if t.get("highway") in (
        None,
        "footway",
        "path",
        "cycleway",
        "steps",
        "pedestrian",
        "track",
        "construction",
        "proposed",
        "bridleway",
        "corridor",
    ):
        continue
    g = json.loads(geom)
    if len(g) < 2:
        continue
    lines.append(transform(L.A_UTM, LineString([(p["lon"], p["lat"]) for p in g])))
    meta.append((wid, t))
tree = STRtree(lines)
print("ways", len(lines))
AN = {
    "primary": 12,
    "secondary": 10,
    "tertiary": 8,
    "trunk": 12,
    "primary_link": 6,
    "secondary_link": 6,
    "tertiary_link": 6,
    "trunk_link": 6,
    "residential": 7,
    "unclassified": 7,
    "living_street": 6,
    "service": 5,
}
rows = []
for f in sorted(glob.glob(L.RES.as_posix() + "/v7/*.json")):
    d = json.load(open(f))
    for v in d["vialidades"][:1]:
        if not v.get("encontrada") or not v.get("geometria"):
            continue
        asf = L._utm(v["geometria"]).buffer(0).simplify(0.7).buffer(0)
        if asf.is_empty:
            continue
        bruta = (
            L._utm(v["geometria_bruta"]).buffer(0).simplify(0.7).buffer(0)
            if v.get("geometria_bruta")
            else asf.buffer(0)
        )
        zona = asf.buffer(15)
        zb = asf.buffer(12)
        idx = tree.query(zona, predicate="intersects")
        main_ids = {s["via_osm_id"] for s in v["segmentos"]}
        mains = [lines[i] for i in idx if meta[i][0] in main_ids]
        ml = unary_union(mains) if mains else None
        mouths, serv = [], []
        for i in idx:
            wid, t = meta[i]
            hw = t.get("highway")
            if wid in main_ids or hw not in AN:
                continue
            if ml is not None and lines[i].distance(ml) < 4:
                seg = lines[i].intersection(zb)
                if not seg.is_empty and seg.length > 0:
                    (
                        serv
                        if hw == "service" and t.get("service") in ("parking_aisle", "driveway")
                        else mouths
                    ).append(seg.buffer(AN[hw] / 2, cap_style=2))
        z_m = unary_union(mouths) if mouths else None
        z_s = unary_union(serv) if serv else None
        out = asf.difference(bruta.buffer(1.0))
        a_in = asf.intersection(bruta.buffer(1.0)).area
        a_m = asf.intersection(z_m).area if z_m is not None else 0
        a_s = asf.intersection(z_s).area if z_s is not None else 0
        a_m_extra = out.intersection(z_m).area if z_m is not None else 0
        L_m = v["longitud_corredor_m"]
        rows.append(
            dict(
                via=os.path.basename(f)[:-5],
                asf_m2=round(asf.area),
                bruta_m2=round(bruta.area),
                asf_en_bruta=round(a_in),
                asf_fuera_bruta=round(out.area),
                mouths_m2=round(a_m),
                servicio_acceso_m2=round(a_s),
                fuera_en_mouths=round(a_m_extra),
                n_mouths=len(mouths),
                ancho_eq=round(asf.area / L_m, 1) if L_m else None,
            )
        )
        print(rows[-1], flush=True)
OUT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs/evaluacion/colosio_componentes_51.csv"
)
with open(OUT, "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print("n vias", len(rows))
