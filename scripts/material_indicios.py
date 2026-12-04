# ruff: noqa: E501
"""Indicios de material (concreto) por vía: OSM surface, PMDUH calle canal, pendiente MDT. No cambia m² del motor.
Salida: docs/evaluacion/material_indicios.csv (+ _tramos.csv con la pendiente). Uso: python scripts/material_indicios.py [v7]"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform, unary_union

from platinus import config, corridor, fuente_mds
from platinus import material_indicios as mi

RAIZ = Path(__file__).resolve().parent.parent
A_UTM = Transformer.from_crs(4326, config.CRS_CALCULO, always_xy=True)


def poligono_motor(v: dict):
    gs = [transform(A_UTM.transform, shape(g)) for k in ("medido", "inferido", "estimado")
          if (g := (v.get("geometrias_categorias") or {}).get(k))]
    return unary_union(gs) if gs else None


def main() -> None:
    ver = sys.argv[1] if len(sys.argv) > 1 else "v7"
    sup = fuente_mds.Superficie.local()
    canales = mi.calles_canal()
    filas, tr_filas = [], []
    for pb in sorted((config.DATA_DIR / "resultados" / ver).glob("*.json")):
        meta = pb.with_suffix(".meta")
        nombre = json.loads(meta.read_text()).get("nombre", pb.stem) if meta.exists() else pb.stem
        v = json.loads(pb.read_text())["vialidades"][0]
        try:
            corr = corridor.identificar(nombre)
        except Exception as exc:  # noqa: BLE001
            print("sin corredor", nombre, str(exc)[:60])
            continue
        tr = mi.tramos_via(corr, sup, canales)
        r = mi.resumen(poligono_motor(v), tr)
        pf, d = r["m2_por_fuente"], r["discrepancias"]
        longs = sum(t["d1"] - t["d0"] for t in tr)
        ev = sum(t["d1"] - t["d0"] for t in tr if t["evaluable"])
        filas.append({"via": nombre, "m2_asignado": r["m2_asignado"], "m2_evaluable_pendiente": r["m2_evaluable_pendiente"],
                      "m2_osm_concreto": pf["osm_concreto"], "m2_pmduh_canal": pf["pmduh_canal"],
                      "m2_pendiente_lt4": pf["pendiente_lt4"], "m2_pendiente_lt4_resoluble": pf["pendiente_lt4_resoluble"],
                      "m2_pendiente_gt6": pf["pendiente_gt6"], "m2_union_indicios": r["m2_union_indicios"],
                      "m2_osm_concreto_sin_apoyo_pendiente": d["osm_concreto_sin_apoyo_pendiente_m2"],
                      "m2_osm_asfalto_con_pendiente_concreto": d["osm_asfalto_con_pendiente_de_concreto_m2"],
                      "m2_motor_total": round(v.get("neta_asfalto_m2", 0.0), 1),
                      "cobertura_mdt_pct": round(100 * ev / longs, 1) if longs else 0.0})
        for t in tr:
            if t["pend"]:
                tr_filas.append({"via": nombre, "way": t["way"], "d_m": round((t["d0"] + t["d1"]) / 2), "osm": t["osm"],
                                 "pendiente_permil": round(1000 * t["pend"][0], 2), "ee_permil": round(1000 * t["pend"][1], 2)})
        print(f"{nombre[:28]:28s} asign={r['m2_asignado']:9.0f} osm={pf['osm_concreto']:8.0f} lt4={pf['pendiente_lt4']:8.0f} "
              f"res={pf['pendiente_lt4_resoluble']:8.0f}")
    out = RAIZ / "docs" / "evaluacion"
    for nombre, rows in (("material_indicios.csv", filas), ("material_indicios_tramos.csv", tr_filas)):
        if rows:
            with (out / nombre).open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
    ee = np.array([r["ee_permil"] for r in tr_filas])
    print("TOTAL", {k: round(sum(r[k] for r in filas)) for k in list(filas[0])[1:-1]})
    if len(ee):
        print("EE pendiente (permil) p50/p90:", np.percentile(ee, [50, 90]).round(2))


if __name__ == "__main__":
    main()
