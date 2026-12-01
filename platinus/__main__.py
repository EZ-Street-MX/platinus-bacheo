"""CLI: python3 -m platinus "Bulevar Solidaridad" [más nombres] [--seg 100] [--json salida.json]."""

import argparse
import json
import sys

from . import config, export, pipeline
from .overpass import OverpassError


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="platinus", description="m² de carpeta asfáltica por vialidad (Hermosillo)"
    )
    p.add_argument("nombres", nargs="+", help="nombre(s) de vialidad")
    p.add_argument("--seg", type=float, default=config.SEGMENTO_M, help="longitud de segmento en m (100)")
    p.add_argument("--ancho-carril", type=float, default=None, help=f"m (supuesto {config.ANCHO_CARRIL_M})")
    p.add_argument(
        "--con-exclusiones", action="store_true", help="forzar exclusiones OSM (por defecto: automáticas con índice)"
    )
    p.add_argument("--json", metavar="ARCHIVO")
    p.add_argument("--csv", metavar="ARCHIVO")
    p.add_argument("--xlsx", metavar="ARCHIVO")
    p.add_argument("--geojson", metavar="ARCHIVO")
    return p


def _imprimir(res: dict) -> None:
    for v in res["vialidades"]:
        if not v.get("encontrada"):
            print(f"[no encontrada] {v['nombre_consultado']}: {'; '.join(v['advertencias'])}")
            continue
        s = v["longitud_por_sentido_m"]
        print(
            f"{v['nombre_osm']}  (consulta '{v['nombre_consultado']}', puntaje {v['puntaje_coincidencia']})"
        )
        print(f"  inicio: {v['cruce_inicial']}  |  fin: {v['cruce_final']}")
        ab, ba = s["A→B"], s["B→A"]
        print(f"  longitud corredor {v['longitud_corredor_m']:,.1f} m  (A→B {ab:,.1f}, B→A {ba:,.1f})")
        print(f"  bruta {v['superficie_bruta_m2']:,.0f} m²  excluidas {v['excluidas_m2']['total']:,.0f}  "
              f"compartida {v['compartida_m2']:,.0f}")  # fmt: skip
        print(f"  NETA ASFALTO {v['neta_asfalto_m2']:,.0f} m²  rango {v['rango_neta_m2']}  "
              f"concreto {v['concreto_m2']:,.0f}  NO CONFIRMADO {v['no_confirmado_m2']:,.0f} "
              f"rango {v['rango_no_confirmado_m2']}")  # fmt: skip
        print(f"  segmentos {len(v['segmentos'])}  confianza (% long.) {v['confianza_pct_longitud']}")
        for aviso in v["advertencias"]:
            print(f"  ! {aviso}")
    t = res["totales"]
    print(f"TOTAL lote: {t['vialidades']} vialidad(es), neta {t['neta_asfalto_m2']:,.0f} m² "
          f"{t['rango_neta_m2']}, no confirmado {t['no_confirmado_m2']:,.0f} m²")  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        res = pipeline.analyze(
            args.nombres,
            args.seg,
            args.ancho_carril,
            consultar_exclusiones=True if args.con_exclusiones else None,
        )
    except OverpassError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    _imprimir(res)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False)
    if args.csv:
        export.a_csv(res, args.csv)
    if args.xlsx:
        export.a_xlsx(res, args.xlsx)
    if args.geojson:
        export.a_geojson(res, args.geojson)
    return 0


if __name__ == "__main__":
    sys.exit(main())
