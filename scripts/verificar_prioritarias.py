"""Lista las vialidades prioritarias con su vía OSM y longitud (km). Desde la raíz:
python -m scripts.verificar_prioritarias [--csv docs/evaluacion/prioritarias.csv]

Usa el índice local (PLATINUS_INDICE_OSM o data/indice_hermosillo.sqlite). La longitud es la del
eje OSM (promedio por sentido), no una medición de superficie.
"""

import argparse
import csv
from pathlib import Path

from platinus import alias, config, corridor
from platinus.prioritarias import PRIORITARIAS


def filas() -> list[dict]:
    salida = []
    for nombre in PRIORITARIAS:
        a = alias.resolver(nombre)
        fila = {"nombre": nombre, "nombre_osm": "", "km": "", "alias": a.confianza if a else "", "nota": ""}
        try:
            c = corridor.identificar(nombre)
            fila.update(nombre_osm=c.nombre_osm, km=f"{c.longitud_corredor_m / 1000:.2f}")
        except corridor.ViaNoEncontrada as exc:
            fila["nota"] = str(exc)
        salida.append(fila)
    return salida


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=Path("docs/evaluacion/prioritarias.csv"))
    args = parser.parse_args()
    if not config.RUTA_INDICE.is_file():
        raise SystemExit(f"falta el índice OSM: {config.RUTA_INDICE}")
    datos = filas()
    args.csv.parent.mkdir(parents=True, exist_ok=True)
    with args.csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["nombre", "nombre_osm", "km", "alias", "nota"])
        w.writeheader()
        w.writerows(datos)
    for d in datos:
        print(f"{d['nombre']:<32} {d['nombre_osm']:<45} {d['km']:>6} {d['alias']}")
    print(f"alias v{alias.VERSION}; sin vía: {sum(not d['km'] for d in datos)} de {len(datos)} -> {args.csv}")


if __name__ == "__main__":
    main()
