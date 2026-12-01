"""Exportación del resultado de `analyze`: CSV, XLSX y GeoJSON."""

import csv
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

COLUMNAS_SEGMENTO = [
    "vialidad", "id", "sentido", "km_ini", "km_fin", "longitud_m", "carriles", "ancho_m",
    "fuente_ancho", "confianza", "material", "area_m2",
]  # fmt: skip
COLUMNAS_RESUMEN = [
    ("nombre_consultado", "Consultado"), ("nombre_osm", "Nombre OSM"), ("cruce_inicial", "Cruce inicial"),
    ("cruce_final", "Cruce final"), ("longitud_corredor_m", "Longitud corredor (m)"),
    ("superficie_bruta_m2", "Bruta (m²)"), ("compartida_m2", "Compartida (m²)"),
    ("neta_asfalto_m2", "Neta asfalto (m²)"), ("no_confirmado_m2", "Material no confirmado (m²)"),
    ("concreto_m2", "Concreto excluido (m²)"),
]  # fmt: skip


def _vialidades(resultado: dict) -> list[dict]:
    return [v for v in resultado["vialidades"] if v.get("encontrada")]


def filas_segmentos(resultado: dict) -> list[list]:
    return [
        [v["nombre_osm"]] + [s[c] for c in COLUMNAS_SEGMENTO[1:]]
        for v in _vialidades(resultado)
        for s in v["segmentos"]
    ]


def a_csv(resultado: dict, ruta: str | Path) -> None:
    with open(ruta, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLUMNAS_SEGMENTO)
        w.writerows(filas_segmentos(resultado))


def _fila_resumen(v: dict) -> list:
    base = [v[k] for k, _ in COLUMNAS_RESUMEN]
    return [*base, v["rango_neta_m2"][0], v["rango_neta_m2"][1], v["excluidas_m2"]["total"]]


def a_xlsx(resultado: dict, ruta: str | Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    ws.append([t for _, t in COLUMNAS_RESUMEN] + ["Neta mín (m²)", "Neta máx (m²)", "Excluidas (m²)"])
    for v in _vialidades(resultado):
        ws.append(_fila_resumen(v))
    t = resultado["totales"]
    ws.append(["TOTAL LOTE", "", "", "", t["longitud_corredor_m"], t["superficie_bruta_m2"],
               t["compartida_m2"], t["neta_asfalto_m2"], t["no_confirmado_m2"], t["concreto_m2"],
               t["rango_neta_m2"][0], t["rango_neta_m2"][1], t["excluidas_m2"]])  # fmt: skip
    for celda in ws[1] + ws[ws.max_row]:
        celda.font = Font(bold=True)
    ws.append([])
    ws.append(["Supuestos (no son mediciones)"])
    for k, val in resultado["supuestos"].items():
        ws.append([k, json.dumps(val, ensure_ascii=False)])
    for v in _vialidades(resultado):
        for aviso in v["advertencias"]:
            ws.append([f"Advertencia {v['nombre_osm']}", aviso])
    seg = wb.create_sheet("Segmentos")
    seg.append(COLUMNAS_SEGMENTO)
    for fila in filas_segmentos(resultado):
        seg.append(fila)
    wb.save(ruta)


def a_geojson(resultado: dict, ruta: str | Path) -> None:
    """FeatureCollection: un Feature por segmento y uno 'neta_asfalto' por vialidad."""
    features = []
    for v in _vialidades(resultado):
        for s in v["segmentos"]:
            props = {k: s[k] for k in COLUMNAS_SEGMENTO[1:]} | {
                "vialidad": v["nombre_osm"],
                "capa": "segmento",
            }
            features.append({"type": "Feature", "properties": props, "geometry": s["geometry"]})
        if v["geometria"]:
            props = {"vialidad": v["nombre_osm"], "capa": "neta_asfalto", "area_m2": v["neta_asfalto_m2"]}
            features.append({"type": "Feature", "properties": props, "geometry": v["geometria"]})
    Path(ruta).write_text(json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8")
