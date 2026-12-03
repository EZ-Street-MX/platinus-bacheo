"""Descarga (reanudable) todas las hojas INEGI ortofoto 1 m (2010) y MDS/MDT 1.5 m que cubren BBOX_CIUDAD.

Caché en data/ortofotos (registro de vigía) y data/mds; lo ya descargado se omite.
Uso: python scripts/descargar_hojas_ciudad.py [--solo-inegi | --solo-mds]"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from platinus import fuente_inegi, fuente_mds  # noqa: E402
from platinus import vigia_imagenes as v  # noqa: E402


def inegi(http) -> dict:
    res = {"hojas": 0, "nuevas": [], "ya": 0, "errores": []}
    for c in fuente_inegi.buscar_inegi(http, fuente_inegi.rejilla()):
        if c["clase"] != "medicion" or v._evaluar(c):
            continue
        res["hojas"] += 1
        if v.registrada(c["origen_id"]):
            res["ya"] += 1
            continue
        destino = v._dir_ortos()
        destino.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(dir=destino) as tmp:
                v.registrar(fuente_inegi.preparar(http, c, Path(tmp) / "imagen.tif"), c)
            res["nuevas"].append(c["hoja"])
            print("INEGI ok", c["hoja"], flush=True)
        except Exception as exc:  # noqa: BLE001
            res["errores"].append(f"{c['hoja']}: {str(exc)[:160]}")
    return res


def mds(http) -> dict:
    res = {"hojas": 0, "nuevas": [], "ya": 0, "errores": []}
    for c in fuente_mds.buscar_mds(http, fuente_inegi.rejilla()):
        res["hojas"] += 1
        if fuente_mds.ruta_hoja(c).exists():
            res["ya"] += 1
            continue
        try:
            fuente_mds.descargar(http, c)
            res["nuevas"].append(f"{c['tipo']}_{c['hoja']}")
            print("MDS ok", c["tipo"], c["hoja"], flush=True)
        except Exception as exc:  # noqa: BLE001
            res["errores"].append(f"{c['hoja']}: {str(exc)[:160]}")
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--solo-inegi", action="store_true")
    ap.add_argument("--solo-mds", action="store_true")
    a = ap.parse_args()
    http = v.Http()
    out = {}
    if not a.solo_mds:
        out["inegi"] = inegi(http)
    if not a.solo_inegi:
        out["mds"] = mds(http)
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
