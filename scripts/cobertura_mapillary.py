"""Cobertura Mapillary (>= 2023, <= 25 m del eje) de las 51 vías prioritarias ->
docs/evaluacion/mapillary_cobertura.csv.

Uso: MLY=... python scripts/cobertura_mapillary.py [--anio 2023] [--dist 25]
[--paso 50] [--solo "Boulevard Morelos"]
"""

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from platinus import corridor  # noqa: E402
from platinus import fuente_mapillary as fm
from platinus.prioritarias import PRIORITARIAS  # noqa: E402

SALIDA = Path(__file__).resolve().parent.parent / "docs" / "evaluacion" / "mapillary_cobertura.csv"
COLS = [
    "via",
    "nombre_osm",
    "estaciones",
    "pct_cubierto",
    "n_fotos",
    "fecha_mas_reciente",
    "n_secuencias",
    "celdas_saturadas",
    "error",
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--anio", type=int, default=fm.ANIO_MIN)
    ap.add_argument("--dist", type=float, default=fm.DIST_MAX_M)
    ap.add_argument("--paso", type=float, default=50.0)
    ap.add_argument("--solo", nargs="*")
    a = ap.parse_args()
    filas = []
    for nombre in a.solo or PRIORITARIAS:
        fila = {"via": nombre}
        try:
            cor = corridor.identificar(nombre)
            meta = fm.obtener(nombre, anio_min=a.anio, dist_max_m=a.dist, corredor=cor)
            fila |= {"nombre_osm": cor.nombre_osm} | fm.cobertura(
                meta, fm._lineas(cor), paso_m=a.paso, dist_max_m=a.dist
            )
        except Exception as e:  # una vía fallida no detiene el lote
            fila["error"] = f"{type(e).__name__}: {e}"[:120]
        print(fila.get("pct_cubierto", fila.get("error")), nombre, flush=True)
        filas.append(fila)
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    with SALIDA.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLS, restval="")
        w.writeheader()
        w.writerows(filas)


if __name__ == "__main__":
    main()
