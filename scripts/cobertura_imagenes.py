"""Cobertura de imágenes recientes por vía (51 prioritarias), fuente y calzada.
Uso: MLY=... python -m scripts.cobertura_imagenes → docs/evaluacion/cobertura_{imagenes,brechas}.csv"""

import csv
from pathlib import Path

from platinus import fuente_fotos as ff
from platinus import prioritarias

OUT = Path("docs/evaluacion")


def main() -> None:
    filas, huecos = [], []
    for v in prioritarias.PRIORITARIAS:
        cals = ff.calzadas(v)
        bb = ff.bbox_calzadas(cals)
        por_fuente = {"mapillary": ff.fotos_mapillary(bb), "panoramax": ff.fotos_panoramax(bb)}
        for fuente, fotos in por_fuente.items():
            for sen, lineas in sorted(cals.items()):
                m = ff.cobertura_calzada(lineas, fotos)
                filas.append({"via": v, "fuente": fuente, "calzada": sen, **m})
        todas = [r for fs in por_fuente.values() for r in fs]
        for sen, lineas in sorted(cals.items()):
            m = ff.cobertura_calzada(lineas, todas)
            filas.append({"via": v, "fuente": "todas", "calzada": sen, **m})
            huecos += [{"via": v, "calzada": sen, **b} for b in ff.brechas(lineas, todas)]
    for nombre, datos in (("cobertura_imagenes.csv", filas), ("cobertura_brechas.csv", huecos)):
        with open(OUT / nombre, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(datos[0]))
            w.writeheader()
            w.writerows(datos)
    print(len(filas), "filas;", len(huecos), "brechas")


if __name__ == "__main__":
    main()
