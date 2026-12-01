"""Construye el índice urbano. Ejecutar desde la raíz: python -m scripts.build_index."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

from platinus import config, indice


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destino", type=Path, default=config.RUTA_INDICE)
    parser.add_argument("--pbf", type=Path, help="extracto Geofabrik local (requiere osmium)")
    args = parser.parse_args()
    if args.pbf:
        os.environ["PLATINUS_OSM_PBF"] = str(args.pbf)
    inicio = perf_counter()
    meta = indice.construir(config.BBOX_CIUDAD, args.destino)
    print(json.dumps({**meta, "construccion_s": round(perf_counter() - inicio, 3)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
