"""Consistencia INEGI (1 m, 2010) vs OAM (~6.5 cm, 2020) en la huella común. Issue #123.

Uso: PLATINUS_DATA_DIR=<dir con ortofotos/ OAM> python -m scripts.comparar_inegi_oam
Es consistencia entre imágenes, no verdad de campo.
"""

import argparse
import csv
import os
from pathlib import Path

from shapely import from_wkb
from shapely.ops import unary_union

CAMPOS = ("vialidad", "m2_oam", "m2_inegi", "dif_pct", "iou", "area_comun_m2")
COBERTURA_MIN_PCT = 30.0


def comparar_geometrias(geom_oam, geom_inegi, huella_comun) -> dict:
    """Recorta ambas geometrías (UTM) a la huella común y compara áreas e IoU."""
    a = geom_oam.intersection(huella_comun)
    b = geom_inegi.intersection(huella_comun)
    m2_a, m2_b = a.area, b.area
    union = a.union(b).area
    return {
        "m2_oam": round(m2_a, 2),
        "m2_inegi": round(m2_b, 2),
        "dif_pct": round(100.0 * (m2_b - m2_a) / m2_a, 2) if m2_a > 0 else "",
        "iou": round(a.intersection(b).area / union, 4) if union > 0 else "",
        "area_comun_m2": round(huella_comun.area, 2),
    }


def leer_csv(ruta: Path) -> list[dict]:
    if not ruta.exists():
        return []
    with ruta.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def guardar_csv(ruta: Path, filas: list[dict]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS, lineterminator="\n")
        w.writeheader()
        w.writerows(filas)


def resumen(filas: list[dict]) -> dict:
    import numpy as np

    d = [abs(float(f["dif_pct"])) for f in filas if f.get("dif_pct") not in ("", None)]
    if not d:
        return {"n": 0}
    return {
        "n": len(d),
        "media_abs_pct": round(float(np.mean(d)), 2),
        "p90_abs_pct": round(float(np.percentile(d, 90)), 2),
    }


def _huella(imgs):
    return unary_union([from_wkb(i["huella"]) for i in imgs])


def _geom_util(v: dict):
    from platinus.unificada import _a_utm

    gc = v["geometrias_categorias"]
    return unary_union([_a_utm(gc["medido"]), _a_utm(gc["inferido"])])


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--csv", type=Path, default=Path("docs/evaluacion/inegi_vs_oam.csv"))
    p.add_argument("--oam", type=Path, help="carpeta ortofotos OAM (def. $PLATINUS_DATA_DIR/ortofotos)")
    p.add_argument("--inegi", type=Path, default=Path("data/ortofotos"))
    a = p.parse_args(argv)
    os.environ.setdefault("PLATINUS_AUTO_INEGI", "0")
    from platinus import ciudad, config, corridor, medicion, names, unificada
    from platinus.prioritarias import PRIORITARIAS

    config.AUTO_INEGI = False
    carpeta_oam = a.oam or config.DATA_DIR / "ortofotos"
    imgs_oam = ciudad.imagenes(carpeta_oam)
    imgs_inegi = [i for i in ciudad.imagenes(a.inegi) if i["fuente"] == "inegi"]
    h_oam = _huella(imgs_oam)
    comun = h_oam.intersection(_huella(imgs_inegi))
    filas = leer_csv(a.csv)
    hechas = {names.normalize(f["vialidad"]) for f in filas}
    for nombre in PRIORITARIAS:
        if names.normalize(nombre) in hechas:
            continue
        try:
            zona, _ = medicion.zona_y_calzadas(corridor.identificar(nombre))
            if zona.intersection(h_oam).area <= 0:
                print(f"{nombre}: sin traslape con OAM", flush=True)
                continue
            medir = unificada.medir_vialidad
            vo = medir(nombre, carpeta=carpeta_oam, registrar_calibracion=False)["vialidades"][0]
            if vo["cobertura_imagen_pct"] < COBERTURA_MIN_PCT:
                print(f"{nombre}: cobertura OAM {vo['cobertura_imagen_pct']} % < 30", flush=True)
                continue
            vi = medir(nombre, carpeta=a.inegi, registrar_calibracion=False)["vialidades"][0]
        except Exception as exc:  # noqa: BLE001
            print(f"{nombre}: {exc}", flush=True)
            continue
        fila = {"vialidad": nombre, **comparar_geometrias(_geom_util(vo), _geom_util(vi), comun)}
        filas.append(fila)
        guardar_csv(a.csv, filas)
        print(fila, flush=True)
    print(resumen(filas))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
