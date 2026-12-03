"""Descarga a data/mds/ las hojas MDS/MDT 1.5 m que tocan las vías de data/resultados/<version>/.
Uso: python scripts/mds_descargar.py [v6]"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from platinus import config, fuente_inegi, fuente_mds, vigia_imagenes

RES = config.DATA_DIR / "resultados"


def main() -> None:
    ver = sys.argv[1] if len(sys.argv) > 1 else "v6"
    pts: set[tuple[float, float]] = set()
    for meta in sorted((RES / ver).glob("*.meta")):
        nombre = json.loads(meta.read_text()).get("nombre", Path(meta).stem)
        try:
            ps = fuente_inegi.puntos_vialidad(nombre, paso_m=1500.0)
            pts |= {(round(x, 2), round(y, 2)) for x, y in ps}
        except Exception as exc:  # noqa: BLE001
            print("sin puntos", nombre, str(exc)[:80])
    http = vigia_imagenes.Http()
    cands = fuente_mds.buscar_mds(http, sorted(pts))
    print(f"{len(pts)} puntos; {len(cands)} productos MDS/MDT")
    for c in cands:
        try:
            r = fuente_mds.descargar(http, c)
            print(c["tipo"], c["hoja"], r.stat().st_size // 1024**2, "MB")
        except Exception as exc:  # noqa: BLE001
            print("ERROR", c["tipo"], c["hoja"], str(exc)[:120])


if __name__ == "__main__":
    main()
