"""FP en huellas OSM (banco común, partición evaluación) de la SALIDA de producción de uno o más motores.

Une medido/inferido/incierto de los JSON `data/resultados/<motor>/<slug>.json` indicados (por categoría, EPSG:4326) y los pasa
al método `geojson:` del banco. Solo cuentan las ventanas de las calles con salida (las demás darían FP 0 por falta de datos):
usar el MISMO conjunto de calles para comparar motores. Uso:
  python -m scripts.fp_huellas_motor --motor v5 --calles "Luis Encinas,Morelos,Navarrete" [--motor-en slug=motor ...]
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path

from shapely.geometry import mapping, shape
from shapely.ops import unary_union

RAIZ = Path(__file__).resolve().parent.parent


def unir(D: Path, motor: str, slugs: list[str]) -> dict:
    por = {"medido": [], "inferido": [], "incierto": []}
    for s in slugs:
        d = json.loads((D / "resultados" / motor / f"{s}.json").read_text(encoding="utf-8"))
        gc = (d.get("vialidades") or [{}])[0].get("geometrias_categorias") or {}
        for c in por:
            g = gc.get(c)
            if not g:
                continue
            gs = [x["geometry"] for x in g["features"]] if g.get("type") == "FeatureCollection" else [g]
            por[c] += [shape(x) for x in gs if x]
    return {c: mapping(unary_union(v)) for c, v in por.items() if v}


def main() -> None:
    from scripts import banco_comun as bc

    ap = argparse.ArgumentParser()
    ap.add_argument("--motor", required=True)
    ap.add_argument("--slugs", required=True, help="slugs separados por coma (carpeta del motor)")
    ap.add_argument("--calles", required=True, help="calles del banco con salida, separadas por coma")
    ap.add_argument("--csv", type=Path, required=True)
    ap.add_argument("--tmp", type=Path, default=Path("/tmp"))
    a = ap.parse_args()
    D = Path(os.environ.get("PLATINUS_DATA_DIR", RAIZ / "data"))
    ruta = a.tmp / f"fp_{a.motor}.json"
    ruta.write_text(json.dumps(unir(D, a.motor, a.slugs.split(","))))
    calles = set(a.calles.split(","))
    vs = [v for v in bc.cargar_particion() if v.particion == "evaluacion" and v.calle in calles]
    filas = bc.evaluar_metodo(bc.metodo_geojson(ruta), vs, None)
    bc.guardar(filas, a.csv)
    r = bc.resumen(list(csv.DictReader(a.csv.open())))
    for k, v in r.items():
        print(k, json.dumps(v, ensure_ascii=False))


if __name__ == "__main__":
    main()
