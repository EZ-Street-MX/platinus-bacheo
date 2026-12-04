"""Re-mide las 51 vías (docs/evaluacion/rango_m2_v8.csv) con el motor actual -> data/resultados/<motor>.

Uso: PLATINUS_CONTINUIDAD=1 python scripts/remedir_51.py --motor v10x [--shard 0/2] [--solo "Calle X" ...]
Reanudable (omite vías con resultado). Insumos locales congelados (sin actualizar calibración).
"""

import argparse
import csv
import os
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--motor", required=True)
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--solo", nargs="*")
    a = ap.parse_args()
    os.environ["PLATINUS_MOTOR"] = a.motor
    from platinus import config, mapa, unificada

    with open(RAIZ / "docs/evaluacion/rango_m2_v8.csv", encoding="utf-8") as f:
        nombres = [r["via"] for r in csv.DictReader(f)]
    if a.solo:
        nombres = a.solo
    i, n = (int(x) for x in a.shard.split("/"))
    for k, nombre in enumerate(nombres):
        if k % n != i or mapa.cargar(nombre, a.motor) is not None:
            continue
        t0 = time.time()
        try:
            res = unificada.medir_auto(
                [nombre], carpeta=config.DATA_DIR / "ortofotos", registrar_calibracion=False
            )
            if not res["vialidades"][0].get("encontrada"):
                raise ValueError("no encontrada")
            mapa.guardar(nombre, res, a.motor)
            print(f"OK {nombre} {time.time() - t0:.0f}s", flush=True)
        except Exception as exc:  # noqa: BLE001 - una vía mala no detiene el lote
            print(f"ERROR {nombre}: {type(exc).__name__}: {exc}"[:300], flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
