"""Mapillary (>= 2023) de toda Hermosillo: metadatos por celda, cobertura por vía y miniaturas 2048 px.

Reanudable (caché por celda y por foto). Token SOLO por env MLY/MAPILLARY_TOKEN. Datos en
$PLATINUS_DATA_DIR/mapillary/_ciudad/ (fuera de git). Imágenes CC BY-SA 4.0 (Mapillary y contribuyentes).
Uso: nice python scripts/mapillary_ciudad.py meta|cobertura|thumbs [--hilos 4]
"""

import argparse
import csv
import json
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from shapely import STRtree
from shapely.geometry import LineString, Point

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from platinus import config, geo  # noqa: E402
from platinus import fuente_mapillary as fm  # noqa: E402

RAIZ = config.DATA_DIR / "mapillary" / "_ciudad"
CELDAS = RAIZ / "celdas"
THUMBS = RAIZ / "thumbs"
CSV = Path(__file__).resolve().parent.parent / "docs" / "evaluacion" / "mapillary_cobertura_ciudad.csv"
INDICE = config.DATA_DIR / "indice_hermosillo.sqlite"
CAMPOS = fm.CAMPOS + ",is_pano"
DIST, PASO, UMBRAL, MUESTREO_M = 25.0, 50.0, 50.0, 10.0


def vias() -> list[dict]:
    """Ways OSM de la red del índice, en UTM."""
    out = []
    for wid, name, tags, geom in sqlite3.connect(INDICE).execute(
        "select id,name,tags_json,geom_json from ways"
    ):
        g = json.loads(geom)
        if len(g) < 2:
            continue
        xy = geo.a_utm([p["lon"] for p in g], [p["lat"] for p in g])
        out.append(
            {
                "id": wid,
                "nombre": name or "",
                "hw": json.loads(tags).get("highway", ""),
                "linea": LineString(xy),
            }
        )
    return out


def celdas_red(vs: list[dict], tam: float = fm.CELDA_GRADOS) -> list[tuple[float, float, float, float]]:
    """Celdas (w,s,e,n) WGS84 que tocan la red (puntos cada ~15 m, margen DIST+5 m); rápido y sin unión."""
    idx = set()
    m = DIST + 5
    for v in vs:
        L = v["linea"].length
        pts = [v["linea"].interpolate(d) for d in np.append(np.arange(0, L, 15.0), L)]
        for dx, dy in ((-m, -m), (m, -m), (-m, m), (m, m), (0, 0)):
            lon, lat = zip(*(geo.punto_a_wgs84(p.x + dx, p.y + dy) for p in pts), strict=True)
            idx.update(
                zip(
                    np.floor(np.array(lon) / tam).astype(int),
                    np.floor(np.array(lat) / tam).astype(int),
                    strict=True,
                )
            )
    return [(i * tam, j * tam, (i + 1) * tam, (j + 1) * tam) for i, j in sorted(idx)]


def cmd_meta(a) -> None:
    fm.CAMPOS = CAMPOS  # clave de caché distinta; añade is_pano
    vs = vias()
    celdas = celdas_red(vs)
    print("celdas", len(celdas), flush=True)
    est: dict = {}

    def get(u, p, h):
        return fm.get_http(u, p, h, reintentos=6, pausa=2.0)

    t0 = time.time()

    def uno(c):
        try:
            fm.consultar_celda(c, fm.ANIO_MIN, get, CELDAS, est)
        except Exception as e:  # se reanuda en la siguiente corrida
            est["fallos"] = est.get("fallos", 0) + 1
            print("fallo", c, str(e)[:80], flush=True)

    with ThreadPoolExecutor(a.hilos) as ex:
        list(ex.map(uno, celdas))
    print(est, f"{time.time() - t0:.0f}s", flush=True)
    consolidar()


def consolidar() -> None:
    import pandas as pd

    filas = {}
    for f in CELDAS.glob("*.json"):
        for d in json.loads(f.read_text()):
            g = (d.get("computed_geometry") or {}).get("coordinates")
            if not g or d.get("captured_at") is None:
                continue
            filas[str(d["id"])] = {
                "id": str(d["id"]),
                "captured_at": int(d["captured_at"]),
                "lon": g[0],
                "lat": g[1],
                "compass": d.get("computed_compass_angle"),
                "camera_type": d.get("camera_type"),
                "camera_parameters": json.dumps(d.get("camera_parameters")),
                "sequence": d.get("sequence"),
                "is_pano": bool(d.get("is_pano")),
                "thumb_2048_url": d.get("thumb_2048_url"),
            }
    df = pd.DataFrame(filas.values())
    df.to_parquet(RAIZ / "imagenes.parquet")
    print("imágenes únicas", len(df), "panos", int(df.is_pano.sum()))


def asignar():
    import pandas as pd

    df = pd.read_parquet(RAIZ / "imagenes.parquet")
    xy = geo.a_utm(df.lon.tolist(), df.lat.tolist())
    df["x"], df["y"] = [p[0] for p in xy], [p[1] for p in xy]
    df["anio"] = pd.to_datetime(df.captured_at, unit="ms").dt.year
    vs = vias()
    arb = STRtree([v["linea"] for v in vs])
    ip, iv = arb.query_nearest([Point(p) for p in xy], max_distance=DIST, all_matches=False)
    df["via_idx"] = -1
    df.iloc[ip, df.columns.get_loc("via_idx")] = iv
    return df, vs


def cmd_cobertura(a) -> None:
    df, vs = asignar()
    asig = df[df.via_idx >= 0]
    print("imágenes", len(df), "asignadas ≤25 m", len(asig), flush=True)
    por_via = {k: g for k, g in asig.groupby("via_idx")}
    grupos: dict = defaultdict(
        lambda: {
            "km": 0.0,
            "km_cub": 0.0,
            "n": 0,
            "pano": 0,
            "anios": Counter(),
            "seqs": set(),
            "ways": 0,
            "hw": Counter(),
        }
    )
    for i, v in enumerate(vs):
        L = v["linea"].length
        g = grupos[v["nombre"] or f"sin_nombre:{v['id']}"]
        g["km"] += L / 1000
        g["ways"] += 1
        g["hw"][v["hw"]] += L
        im = por_via.get(i)
        if im is None:
            continue
        ds = np.arange(PASO / 2, L, PASO) if L > PASO else np.array([L / 2])
        est = [v["linea"].interpolate(d) for d in ds]
        px, py = im.x.values, im.y.values
        cub = sum(1 for p in est if (np.hypot(px - p.x, py - p.y) <= DIST).any())
        g["km_cub"] += L / 1000 * cub / len(est)
        g["n"] += len(im)
        g["pano"] += int(im.is_pano.sum())
        g["anios"].update(im.anio.tolist())
        g["seqs"].update(im.sequence.tolist())
    anios = sorted({y for g in grupos.values() for y in g["anios"]})
    cols = [
        "via",
        "tipo_via",
        "n_ways",
        "km",
        "km_cubiertos",
        "pct_cubierto",
        "n_imagenes",
        "n_pano",
        "n_secuencias",
    ]
    cols += [f"imgs_{y}" for y in anios]
    CSV.parent.mkdir(parents=True, exist_ok=True)
    with CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for k, g in sorted(grupos.items(), key=lambda t: -t[1]["km"]):
            fila = [k, g["hw"].most_common(1)[0][0], g["ways"], f"{g['km']:.3f}", f"{g['km_cub']:.3f}"]
            fila += [f"{100 * g['km_cub'] / g['km']:.1f}", g["n"], g["pano"], len(g["seqs"])]
            w.writerow(fila + [g["anios"].get(y, 0) for y in anios])
    tot = sum(g["km"] for g in grupos.values())
    cub = sum(g["km_cub"] for g in grupos.values())
    print(f"red {tot:.1f} km, con fotos 2023+ {cub:.1f} km ({100 * cub / tot:.1f} %) -> {CSV}")


def cmd_thumbs(a) -> None:
    df, vs = asignar()
    cov = {}
    with CSV.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            cov[r["via"]] = float(r["pct_cubierto"])
    df = df[(df.via_idx >= 0) & (~df.is_pano)].copy()
    df["via"] = [vs[i]["nombre"] or f"sin_nombre:{vs[i]['id']}" for i in df.via_idx]
    df = df[df.via.map(lambda k: cov.get(k, 0) >= UMBRAL)]
    sel = []
    for _, g in df.sort_values("captured_at").groupby(["via", "sequence"]):
        ult = None
        for r in g.itertuples():
            if ult is None or np.hypot(r.x - ult[0], r.y - ult[1]) >= MUESTREO_M:
                sel.append(r)
                ult = (r.x, r.y)
    print("vías ≥50 %:", df.via.nunique(), "fotos muestreadas:", len(sel), flush=True)
    THUMBS.mkdir(parents=True, exist_ok=True)
    pend = {r.id: r for r in sel if not (THUMBS / f"{r.id}.jpg").is_file()}
    print("pendientes", len(pend), flush=True)
    est = Counter()

    def bajar(r):
        f = THUMBS / f"{r.id}.jpg"
        url = r.thumb_2048_url
        for i in range(4):
            try:
                if not url or i == 2:  # URL caducada: re-consulta
                    j = fm.get_http(
                        f"https://graph.mapillary.com/{r.id}", {"fields": "thumb_2048_url"}, fm._cabeceras()
                    )
                    url = j.get("thumb_2048_url")
                b = fm._bytes_http(url)
                if b:
                    tmp = f.with_suffix(".tmp")
                    tmp.write_bytes(b)
                    tmp.rename(f)
                    est["ok"] += 1
                    return
            except Exception:  # noqa: BLE001
                time.sleep(2**i)
        est["fallo"] += 1

    with ThreadPoolExecutor(a.hilos) as ex:
        list(ex.map(bajar, pend.values()))
    n = list(THUMBS.glob("*.jpg"))
    print(dict(est), "fotos en disco", len(n), f"{sum(p.stat().st_size for p in n) / 1e9:.2f} GB")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["meta", "cobertura", "thumbs"])
    ap.add_argument("--hilos", type=int, default=4)
    a = ap.parse_args()
    RAIZ.mkdir(parents=True, exist_ok=True)
    {"meta": cmd_meta, "cobertura": cmd_cobertura, "thumbs": cmd_thumbs}[a.cmd](a)
