"""Refutación con Mapillary map_features (objetos verticales de borde, >= 2023) de v5 y v8.

Criterio fijado en docs/research/mapillary-features.md. Salidas: docs/evaluacion/mapillary_features.csv (tramo-lado) y
mapillary_features_tasas.csv. Uso: MLY=... PLATINUS_DATA_DIR=... python scripts/mapillary_features.py [v5 v8] [--solo X]
Token solo por entorno (MLY / MAPILLARY_TOKEN); nunca se escribe en archivos.
"""

# ruff: noqa: E501
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from shapely.geometry import LineString

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import mds_refutacion as mds  # noqa: E402  (reutiliza poligono_motor, semis_motor, ic_boot, A_UTM)

from platinus import config, corridor  # noqa: E402
from platinus import fuente_mapillary as fm  # noqa: E402

URL = "https://graph.mapillary.com/map_features"
CAMPOS = "id,object_value,geometry,first_seen_at,last_seen_at"
LIMITE_API, CELDA, MIN_CELDA, BUFFER_M = 2000, 0.004, 0.0005, 40.0
CACHE = config.DATA_DIR / "mapillary" / "_features"
ANIO_MIN = "2023-01-01"
TRAMO_M, LAT_MIN_M, LAT_MAX_M, MARGEN_M = 50.0, 3.0, 30.0, 0.5  # criterio fijo
PRIM = ("object--support--utility-pole", "object--support--pole", "object--street-light", "object--fire-hydrant",
        "object--support--traffic-sign-frame")
PRIM_PREF = ("object--traffic-sign--",)
SEMAFORO_PREF = ("object--traffic-light",)
CLASES = mds.CLASES


def es_primario(v: str) -> bool:
    return v in PRIM or v.startswith(PRIM_PREF)


def es_semaforo(v: str) -> bool:
    return v.startswith(SEMAFORO_PREF)


def celda(c: tuple, estado: dict) -> list[dict]:
    """Features de una celda (caché por bbox); subdivide en 4 si llega al límite."""
    f = CACHE / f"{hashlib.sha1(f'{c}|{CAMPOS}'.encode()).hexdigest()[:16]}.json"
    if f.is_file():
        return json.loads(f.read_text())
    params = {"bbox": ",".join(f"{v:.6f}" for v in c), "fields": CAMPOS, "limit": LIMITE_API}
    datos = fm.get_http(URL, params, fm._cabeceras(), reintentos=5, pausa=2.0).get("data", [])
    estado["consultas"] = estado.get("consultas", 0) + 1
    w, s, e, n = c
    if len(datos) >= LIMITE_API:
        if (e - w) / 2 >= MIN_CELDA:
            mw, mn = (w + e) / 2, (s + n) / 2
            datos = []
            for sub in ((w, s, mw, mn), (mw, s, e, mn), (w, mn, mw, n), (mw, mn, e, n)):
                datos += celda(sub, estado)
        else:
            estado["saturadas"] = estado.get("saturadas", 0) + 1
    CACHE.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(datos))
    return datos


def objetos_via(lineas: list, estado: dict) -> np.ndarray:
    """Array (n, 3): x, y (UTM), tipo 0 = primario, 1 = semáforo; filtra last_seen >= 2023 y dedup por id."""
    vistos, out = set(), []
    for c in fm._celdas_cubren(lineas, BUFFER_M, CELDA):
        for d in celda(c, estado):
            if d["id"] in vistos or str(d.get("last_seen_at", ""))[:10] < ANIO_MIN:
                continue
            vistos.add(d["id"])
            ov = d.get("object_value", "")
            if not (es_primario(ov) or es_semaforo(ov)) or not d.get("geometry"):
                continue
            lon, lat = d["geometry"]["coordinates"][:2]
            x, y = mds.A_UTM.transform(lon, lat)
            out.append((x, y, 0 if es_primario(ov) else 1))
    return np.array(out, float).reshape(-1, 3)


def topes(obj: np.ndarray, p, u, a: float) -> dict:
    """Menor distancia lateral por lado (izq=+n) de objetos dentro del tramo; None si no hay."""
    res = {k: [None, None] for k in ("prim", "sem", "prim5")}
    if not len(obj):
        return res
    n = np.array([-u[1], u[0]])
    dx, dy = obj[:, 0] - p[0], obj[:, 1] - p[1]
    t, s = dx * u[0] + dy * u[1], dx * n[0] + dy * n[1]
    dentro = np.abs(t) <= a / 2
    for i, signo in enumerate((1, -1)):
        lat = signo * s
        ok = dentro & (lat >= LAT_MIN_M) & (lat <= LAT_MAX_M)
        for k, m in (("prim", obj[:, 2] == 0), ("sem", np.ones(len(obj), bool)), ("prim5", (obj[:, 2] == 0) & (lat >= 5))):
            v = lat[ok & m]
            res[k][i] = float(v.min()) if len(v) else None
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("motores", nargs="*", default=["v5", "v8"])
    ap.add_argument("--solo", nargs="*")
    a = ap.parse_args()
    va, vb = a.motores[:2]
    res = config.DATA_DIR / "resultados"
    filas, estado = [], {}
    for pb in sorted((res / vb).glob("*.json")):
        pa = res / va / pb.name
        meta = pb.with_suffix(".meta")
        nombre = json.loads(meta.read_text()).get("nombre", pb.stem) if meta.exists() else pb.stem
        if not pa.exists() or (a.solo and nombre not in a.solo):
            continue
        try:
            corr = corridor.identificar(nombre)
        except Exception as exc:  # noqa: BLE001
            print("sin corredor", nombre, str(exc)[:60])
            continue
        polA = mds.poligono_motor(json.loads(pa.read_text())["vialidades"][0])
        polB = mds.poligono_motor(json.loads(pb.read_text())["vialidades"][0])
        lineas = [LineString(v.xy) for v in corr.vias if len(v.xy) >= 2]
        obj = objetos_via(lineas, estado)
        n0 = len(filas)
        for ln in lineas:
            for k in range(int(np.ceil(ln.length / TRAMO_M))):
                d0, d1 = k * TRAMO_M, min((k + 1) * TRAMO_M, ln.length)
                dc, aa = (d0 + d1) / 2, d1 - d0
                pt = ln.interpolate(dc)
                q0, q1 = ln.interpolate(max(0, dc - 5)), ln.interpolate(min(ln.length, dc + 5))
                u = np.array([q1.x - q0.x, q1.y - q0.y])
                if np.hypot(*u) < 1e-6:
                    continue
                u /= np.hypot(*u)
                p = np.array([pt.x, pt.y])
                nn = np.array([-u[1], u[0]])
                sa, sb = mds.semis_motor(polA, p, nn), mds.semis_motor(polB, p, nn)
                if sa is None or sb is None:
                    continue
                tp = topes(obj, p, u, aa)
                for lado, i in (("izq", 0), ("der", 1)):
                    if max(sa[i], sb[i]) <= 0:
                        continue
                    filas.append({"via": nombre, "d_m": round(dc), "lado": lado, f"semi_{va}": round(sa[i], 2),
                                  f"semi_{vb}": round(sb[i], 2), "ancho_m": round(sb[0] + sb[1], 2),
                                  "tope_m": _r(tp["prim"][i]), "tope_semaforo_m": _r(tp["sem"][i]),
                                  "tope_min5_m": _r(tp["prim5"][i])})
        con = sum(r["tope_m"] != "" for r in filas[n0:])
        print(f"{nombre[:28]:28s} obj={len(obj):5d} tramo_lado={len(filas) - n0:4d} con_tope={con}", flush=True)
    print("consultas HTTP", estado.get("consultas", 0), "celdas saturadas", estado.get("saturadas", 0))
    out = RAIZ / "docs" / "evaluacion"
    _csv(out / "mapillary_features.csv", filas)
    _csv(out / "mapillary_features_tasas.csv", tasas(filas, va, vb))


def _r(x):
    return "" if x is None else round(x, 2)


def _csv(ruta: Path, filas: list[dict]) -> None:
    with ruta.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)


def tasas(filas: list[dict], va: str, vb: str) -> list[dict]:
    def viol(r, v, col, margen):
        return r[f"semi_{v}"] > r[col] - margen

    def tasa(rs, v, **kw):
        return 100 * np.mean([viol(r, v, **kw) for r in rs]) if rs else np.nan

    def dif(rs, **kw):
        return tasa(rs, va, **kw) - tasa(rs, vb, **kw)

    out = []
    base = {"col": "tope_m", "margen": MARGEN_M}
    for nom, lo, hi in (*CLASES, ("todas", 0, 1e9)):
        for var, kw in (("primario", {}), ("margen0", {"margen": 0.0}), ("margen1.5", {"margen": 1.5}),
                        ("con_semaforos", {"col": "tope_semaforo_m"}), ("lat_min5", {"col": "tope_min5_m"})):
            kw = base | kw
            rs = [r for r in filas if lo <= r["ancho_m"] < hi and r[kw["col"]] != ""]
            if not rs:
                continue
            vc = sorted({r["via"] for r in rs})
            fila = {"clase": nom, "variante": var, "n_tramo_lado": len(rs), "n_vias": len(vc)}
            for v in (va, vb):
                lo_, hi_ = mds.ic_boot(vc, rs, lambda m, v=v, kw=kw: tasa(m, v, **kw))
                fila |= {f"tasa_{v}_pct": round(tasa(rs, v, **kw), 1), f"ic_{v}": f"[{lo_:.1f}; {hi_:.1f}]"}
            lo_, hi_ = mds.ic_boot(vc, rs, lambda m, kw=kw: dif(m, **kw))
            fila |= {f"dif_{va}_menos_{vb}_pp": round(dif(rs, **kw), 1), "ic_dif": f"[{lo_:.1f}; {hi_:.1f}]"}
            out.append(fila)
    return out


if __name__ == "__main__":
    main()
