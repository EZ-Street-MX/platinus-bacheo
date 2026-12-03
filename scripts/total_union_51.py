"""Total de las 51 vías sin doble conteo: unión geométrica de medido+inferido (y de incierto) por motor.

Uso: python scripts/total_union_51.py [motor ...]  (por defecto v7 v5). Lee docs/evaluacion/rango_m2_v7.csv para la lista.
"""
import csv
import json
import sys
from pathlib import Path

import shapely
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform

RAIZ = Path(__file__).resolve().parents[1]
RES = RAIZ / "data" / "resultados"
_A_UTM = Transformer.from_crs(4326, 32612, always_xy=True).transform


def _geoms(g: dict | None) -> list:
    if not g:
        return []
    if g.get("type") == "FeatureCollection":
        return [x for f in g.get("features", []) for x in _geoms(f.get("geometry"))]
    return [transform(_A_UTM, shape(g))]


def _slugs() -> dict[str, str]:
    nombres = {r["via"] for r in csv.DictReader(open(RAIZ / "docs/evaluacion/rango_m2_v7.csv"))}
    out = {}
    for meta in (RES / "v7").glob("*.meta"):
        n = json.loads(meta.read_text()).get("nombre", "")
        if n in nombres:
            out[n] = meta.stem
    return out


def _union(motor: str, slugs: dict[str, str], cats: tuple[str, ...]) -> tuple[float, float]:
    geoms, suma = [], 0.0
    for slug in slugs.values():
        p = RES / motor / f"{slug}.json"
        if not p.exists():
            continue
        for v in json.loads(p.read_text())["vialidades"]:
            for c in cats:
                for g in _geoms((v.get("geometrias_categorias") or {}).get(c)):
                    suma += g.area
                    geoms.append(g)
    return suma, shapely.union_all(geoms).area if geoms else 0.0


if __name__ == "__main__":
    slugs = _slugs()
    print(f"vías: {len(slugs)}")
    for m in sys.argv[1:] or ["v7", "v5"]:
        for cats in (("medido", "inferido"), ("incierto",)):
            s, u = _union(m, slugs, cats)
            print(f"{m} {'+'.join(cats)}: suma {s:,.0f} m², unión {u:,.0f} m², doble conteo {s - u:,.0f} m²")
