"""Ancho por tramo de 50 m (método v2 SIN cambios: scripts/calle_lote.py + scripts/poc/calle_medir.py) en las vías de la
ciudad con miniaturas Mapillary 2023+ (docs/research/mapillary-ciudad.md), excluyendo las vías prioritarias ya medidas.

Salida: data/resultados/mapillary_ciudad/<slug>.geojson por grupo de vía (nombre o sin_nombre:<way>) y
docs/evaluacion/anchos_mapillary_ciudad.csv. Reanudable; token SOLO por env MLY.
Referencia RELATIVA con sesgo conocido (+21 % vs 2010, n=12), NO es un m² medido.
Uso: MLY=... nice python scripts/mapillary_ciudad_medir.py medir [--max N] [--min-pct 50] | resumen"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import calle_lote as cl  # noqa: E402  (hace chdir a la raíz y define el método v2)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from shapely import STRtree  # noqa: E402
from shapely.geometry import Point  # noqa: E402

from platinus import config, corridor, geo, mapa  # noqa: E402

cf, cm = cl.cf, cl.cm
SALIDA = cl.RAIZ / "data" / "resultados" / "mapillary_ciudad"
CSV_IN = cl.RAIZ / "docs" / "evaluacion" / "mapillary_cobertura_ciudad.csv"
CSV_OUT = cl.RAIZ / "docs" / "evaluacion" / "anchos_mapillary_ciudad.csv"
PARQUET = config.DATA_DIR / "mapillary" / "_ciudad" / "imagenes.parquet"
INDICE = config.DATA_DIR / "indice_hermosillo.sqlite"
SESGO = "+21 % vs 2010 (n=12): referencia relativa de ancho actual, NO es un m² medido"
EXCL_51_M = 30.0


def slug_grupo(via: str) -> str:
    return "sin-nombre-" + via.split(":", 1)[1] if via.startswith("sin_nombre:") else mapa._etiqueta(via)


def ways_grupo(grupos: set[str]) -> dict[str, list]:
    """grupo -> [corridor.Via] (ways del índice OSM en UTM)."""
    out: dict[str, list] = {}
    for wid, name, tags, geom in sqlite3.connect(INDICE).execute("select id,name,tags_json,geom_json from ways"):
        k = name or f"sin_nombre:{wid}"
        if k not in grupos:
            continue
        g = json.loads(geom)
        if len(g) < 2:
            continue
        xy = geo.a_utm([p["lon"] for p in g], [p["lat"] for p in g])
        out.setdefault(k, []).append(corridor.Via(id=wid, tags=json.loads(tags), nodos=[], xy=[tuple(p) for p in xy]))
    return out


def estaciones_grupo(vias, paso=50.0):
    """Como calle_lote.estaciones, con sentidos por corridor.asignar_sentido sobre el eje del grupo (misma lógica del corredor)."""
    if not vias:
        return []
    base = [v for v in vias if not v.es_enlace] or vias
    eje = corridor.eje_principal([p for v in base for p in v.xy])
    out = []
    for v in vias:
        sen = corridor.asignar_sentido(v, eje)
        if v.linea is None or sen not in ("A→B", "B→A", "ambos"):
            continue
        L = v.linea.length
        for d in np.arange(paso / 2, L, paso):
            p0, p1, q = v.linea.interpolate(d), v.linea.interpolate(min(d + 3, L)), v.linea.interpolate(max(d - 3, 0))
            dx, dy = p1.x - q.x, p1.y - q.y
            n = float(math.hypot(dx, dy)) or 1.0
            out.append((f"{v.id}:{int(d)}", float(p0.x), float(p0.y), dx / n, dy / n, sen))
    return out


def estaciones_51() -> STRtree:
    pts = []
    for f in (cl.RAIZ / "data" / "resultados" / "mapillary").glob("*_cobertura.geojson"):
        for ft in json.loads(f.read_text())["features"]:
            pts.append(Point(*cm.L2U.transform(*ft["geometry"]["coordinates"])))
    return STRtree(pts)


def medir_grupo(via, vias, arb51, xy_img, tipo):
    ests = estaciones_grupo(vias)
    n0 = len(ests)
    ests = [e for e in ests if len(arb51.query(Point(e[1], e[2]).buffer(EXCL_51_M))) == 0]
    # solo estaciones con alguna foto 2023+ a <= 30 m (el resto devolvería 0 imágenes en la API)
    ests = [e for e in ests if (np.hypot(xy_img[:, 0] - e[1], xy_img[:, 1] - e[2]) <= 30).any()]
    if not ests:
        return None, n0
    with ThreadPoolExecutor(6) as ex:
        met = list(ex.map(cf.consulta, ests))
    errs = sum(1 for m in met if m["err"])
    if errs > len(met) * 0.2:
        raise RuntimeError(f"{errs}/{len(met)} consultas Mapillary con error")
    filas, _hg = cl.medir_estaciones(met)
    fc = cl.contrato(met, filas)
    for f in fc["features"]:
        f["properties"].update(capa="Ancho actual (fotos 2023+)", grupo=via, tipo_via=tipo, sesgo_conocido=SESGO)
    return fc, n0


def cmd_medir(a):
    if not os.environ.get("MLY"):
        sys.exit("falta variable de entorno MLY")
    filas = [r for r in csv.DictReader(CSV_IN.open(encoding="utf-8")) if float(r["pct_cubierto"] or 0) >= a.min_pct]
    tipos = {r["via"]: r["tipo_via"] for r in filas}
    SALIDA.mkdir(parents=True, exist_ok=True)
    pend = [r["via"] for r in filas if a.forzar or not (SALIDA / f"{slug_grupo(r['via'])}.geojson").exists()]
    if a.max:
        pend = pend[: a.max]
    print("grupos con cobertura >= %g %%: %d; pendientes %d" % (a.min_pct, len(filas), len(pend)), flush=True)
    W = ways_grupo(set(pend))
    arb51 = estaciones_51()
    df = pd.read_parquet(PARQUET, columns=["lon", "lat"])
    xy = np.array(geo.a_utm(df.lon.tolist(), df.lat.tolist()))
    for i, via in enumerate(pend):
        t0 = time.time()
        try:
            fc, n0 = medir_grupo(via, W.get(via, []), arb51, xy, tipos[via])
            if fc is None:  # nada que medir (todo dentro de las 51 o sin fotos): marcador vacío para reanudar
                fc = {"type": "FeatureCollection", "features": []}
            cl._dump(SALIDA / f"{slug_grupo(via)}.geojson", fc)
            c = sum(1 for x in fc["features"] if x["properties"]["completo"])
            print(f"[{i + 1}/{len(pend)}] {via}: {n0} est, {len(fc['features'])} tramos, {c} completos, {time.time() - t0:.0f}s", flush=True)
        except Exception as ex:  # noqa: BLE001
            cl._error(via, f"{type(ex).__name__}: {ex}")
            print("ERROR", via, str(ex)[:100], flush=True)


def cmd_resumen(_a):
    tipos = {r["via"]: r["tipo_via"] for r in csv.DictReader(CSV_IN.open(encoding="utf-8"))}
    cols = ["grupo", "slug", "tipo_via", "n_tramos", "n_completos", "longitud_medida_m", "ancho_mediano_m", "ancho_p10_m", "ancho_p90_m",
            "n_fotos", "fecha_mas_reciente", "sesgo_conocido"]
    n = 0
    with CSV_OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for f in sorted(SALIDA.glob("*.geojson")):
            fs = json.loads(f.read_text())["features"]
            if not fs:
                continue
            P = [x["properties"] for x in fs]
            an = [p["ancho_m"] for p in P if p.get("ancho_m") is not None]
            via = P[0]["grupo"]
            est = [round(float(v), 1) for v in (np.median(an), np.percentile(an, 10), np.percentile(an, 90))] if an else ["", "", ""]
            w.writerow([via, f.stem, tipos.get(via, ""), len(P), len(an), len(P) * 50, *est,
                        sum(p["n_fotos"] for p in P), max(p["fecha_mas_reciente"] for p in P), SESGO])
            n += 1
    print("grupos con tramos:", n, "->", CSV_OUT)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["medir", "resumen"])
    ap.add_argument("--min-pct", type=float, default=50.0)
    ap.add_argument("--max", type=int)
    ap.add_argument("--forzar", action="store_true")
    a = ap.parse_args()
    {"medir": cmd_medir, "resumen": cmd_resumen}[a.cmd](a)
