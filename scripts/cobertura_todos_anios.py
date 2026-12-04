"""Cobertura Mapillary 2011+ (<= 25 m del eje) de las 51 vías prioritarias, por periodo ->
docs/evaluacion/mapillary_cobertura_todos_anios.csv. Metadatos en data/mapillary/<slug>/meta_todos.json
(no toca meta.json 2023+). Con --miniaturas baja thumb_2048 de fotos nuevas (<2023) a thumbs_todos/,
máx. 1 cada 10 m por secuencia y sentido de marcha.

Uso: MLY=... nice python scripts/cobertura_todos_anios.py [--solo Vía ...] [--miniaturas]
"""

import argparse
import csv
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shapely.geometry import MultiPoint  # noqa: E402

from platinus import corridor, geo  # noqa: E402
from platinus import fuente_mapillary as fm  # noqa: E402
from platinus.prioritarias import PRIORITARIAS  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "docs" / "evaluacion" / "mapillary_cobertura_todos_anios.csv"
TMP = fm.RAIZ / "_todos_meta"
PERIODOS = {
    "2011_2015": (2011, 2015),
    "2016_2019": (2016, 2019),
    "2020_2022": (2020, 2022),
    "2023_mas": (2023, 9999),
}
COLS = (
    ["via", "estaciones", "pct_2023_mas_previo", "pct_todos", "n_fotos_todos"]
    + [f"pct_{k}" for k in PERIODOS]
    + [f"n_{k}" for k in PERIODOS]
    + ["pct_antes_2023", "error"]
)


def _anio(r):
    return datetime.fromtimestamp(r["captured_at"] / 1000, UTC).year


def _xy(imgs):
    cs = [r["computed_geometry"]["coordinates"] for r in imgs]
    return geo.a_utm([c[0] for c in cs], [c[1] for c in cs])


def _pct(est, imgs):
    if not imgs:
        return 0.0
    mp = MultiPoint(_xy(imgs))
    return round(100 * sum(1 for p in est if p.distance(mp) <= fm.DIST_MAX_M) / len(est), 1)


def miniaturas(meta, paso_m=10.0):
    """1 foto cada paso_m por (secuencia, sentido de marcha) entre las <2023; las baja (reanudable)."""
    sel, ult = [], {}
    for r in sorted(meta["imagenes"], key=lambda r: (str(r["sequence"]), r["captured_at"])):
        if _anio(r) >= 2023 or not r.get("thumb_2048_url"):
            continue
        ang = r.get("computed_compass_angle") or 0
        k = (r["sequence"], int(((ang + 90) % 360) // 180))  # dos sentidos opuestos
        x, y = _xy([r])[0]
        u = ult.get(k)
        if u is None or ((x - u[0]) ** 2 + (y - u[1]) ** 2) ** 0.5 >= paso_m:
            sel.append(r)
            ult[k] = (x, y)
    d = fm.RAIZ / meta["slug"] / "thumbs_todos"
    d.mkdir(parents=True, exist_ok=True)
    def bajar(r):
        f = d / f"{r['id']}.jpg"
        if f.is_file() and f.stat().st_size > 0:
            return 0
        try:
            f.write_bytes(fm._bytes_http(r["thumb_2048_url"]))
            return 1
        except Exception:  # noqa: BLE001
            return 0

    with ThreadPoolExecutor(8) as ex:
        nb = sum(ex.map(bajar, sel))
    return len(sel), nb


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--solo", nargs="*")
    ap.add_argument("--miniaturas", action="store_true")
    a = ap.parse_args()
    filas = []
    for nombre in a.solo or PRIORITARIAS:
        fila = {"via": nombre}
        try:
            cor = corridor.identificar(nombre)
            meta = fm.obtener(nombre, anio_min=2011, corredor=cor, raiz=TMP)
            destino = fm.RAIZ / meta["slug"]
            destino.mkdir(parents=True, exist_ok=True)
            (destino / "meta_todos.json").write_text(json.dumps(meta, ensure_ascii=False))
            est = fm.estaciones(fm._lineas(cor), 50.0)
            imgs = meta["imagenes"]
            fila |= {
                "estaciones": len(est),
                "pct_todos": _pct(est, imgs),
                "n_fotos_todos": len(imgs),
                "pct_antes_2023": _pct(est, [r for r in imgs if _anio(r) < 2023]),
            }
            for k, (a0, a1) in PERIODOS.items():
                sub = [r for r in imgs if a0 <= _anio(r) <= a1]
                fila[f"pct_{k}"], fila[f"n_{k}"] = _pct(est, sub), len(sub)
            prev = destino / "meta.json"
            if prev.is_file():
                m0 = json.loads(prev.read_text())
                fila["pct_2023_mas_previo"] = fm.cobertura(m0, fm._lineas(cor))["pct_cubierto"]
            if a.miniaturas:
                n, nb = miniaturas(meta)
                print("thumbs", nombre, n, nb, flush=True)
        except Exception as e:  # noqa: BLE001
            fila["error"] = f"{type(e).__name__}: {e}"[:120]
        print(fila.get("pct_todos", fila.get("error")), nombre, flush=True)
        filas.append(fila)
    with SALIDA.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLS, restval="")
        w.writeheader()
        w.writerows(filas)


if __name__ == "__main__":
    main()
