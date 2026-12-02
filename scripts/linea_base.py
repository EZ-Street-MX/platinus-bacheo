"""Línea base / ablación: mide vías con el motor actual y agrega una fila por vía a un CSV.

Uso: python scripts/linea_base.py --csv out.csv [--etiqueta base] [--json-dir dir] "<vía>" ...
Los componentes se apagan con las variables de entorno existentes (PLATINUS_EXISTENCIA=0, ...).
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import time
from pathlib import Path

CAMPOS = ["etiqueta", "via", "medido_m2", "inferido_m2", "estimado_m2", "incierto_m2", "cobertura_pct",
          "tiempo_s", "version", "causas_m2"]  # fmt: skip


def ablar(nombre: str) -> None:
    """Apaga un componente del motor (solo experimento; no cambia el código)."""
    import shapely

    from platinus import config, contexto, unificada

    if nombre == "sin_existencia":
        config.EXIST_ACTIVO = False
    elif nombre == "sin_coreg_eje":
        config.COREG_EJE_ACTIVO = False
    elif nombre == "sin_cota_adaptativa":
        contexto._extender_cota = lambda *a, **k: None
    elif nombre == "sin_tramos_evidencia":
        unificada._tramos_sin_evidencia = lambda *a, **k: shapely.Polygon()
    elif nombre == "sin_corte_gap":
        config.GAP_MAX_M = 1e9
    elif nombre == "sin_corte_salto_ancho":
        config.CTX_SALTO_ANCHO_MAX_M = 1e9
    elif nombre == "sin_corte_topologia":
        config.CTX_TOPO_DIST_M = 0.0
    elif nombre != "base":
        raise SystemExit(f"componente desconocido: {nombre}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("vias", nargs="+")
    p.add_argument("--csv", required=True)
    p.add_argument("--etiqueta", default="base")
    p.add_argument("--json-dir")
    p.add_argument("--ablar", default="base")
    a = p.parse_args(argv)
    from platinus import cache_medicion

    cache_medicion.ejecutar = lambda espacio, clave, calcular: calcular()  # tiempos y ablación reales
    ablar(a.ablar)
    from platinus import unificada

    ver = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    nuevo = not Path(a.csv).exists()
    for via in a.vias:
        t0 = time.time()
        res = unificada.medir_auto([via])
        v = res["vialidades"][0]
        dt = round(time.time() - t0, 1)
        if not v.get("encontrada"):
            print(f"[no encontrada] {via}", file=sys.stderr)
            continue
        m = v["m2_por_categoria"]
        fila = {"etiqueta": a.etiqueta, "via": v["nombre_osm"], "medido_m2": m["medido"],
                "inferido_m2": m["inferido"], "estimado_m2": m["estimado"], "incierto_m2": m["incierto"],
                "cobertura_pct": v["cobertura_imagen_pct"], "tiempo_s": dt, "version": ver,
                "causas_m2": json.dumps(v.get("incierto_causas_m2", {}), ensure_ascii=False)}  # fmt: skip
        with open(a.csv, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, CAMPOS)
            if nuevo:
                w.writeheader()
                nuevo = False
            w.writerow(fila)
        if a.json_dir:
            Path(a.json_dir).mkdir(parents=True, exist_ok=True)
            (Path(a.json_dir) / f"{a.etiqueta}_{v['nombre_osm'].replace(' ', '_')}.json").write_text(
                json.dumps(res, ensure_ascii=False), encoding="utf-8")
        print(fila["via"], m, dt, "s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
