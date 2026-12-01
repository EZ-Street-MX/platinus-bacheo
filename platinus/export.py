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


def _hoja_estimacion(wb: Workbook, resultado: dict, titulo: str) -> None:
    ws = wb.active
    ws.title = titulo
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


COLUMNAS_MEDICION = [
    ("nombre_consultado", "Consultado"), ("nombre_osm", "Nombre OSM"),
    ("no_confirmado_m2", "Material sin confirmar (m²)"),
    ("asfalto_m2", "Asfalto medido (m²)"), ("concreto_m2", "Concreto medido (m²)"),
    ("desconocido_m2", "Desconocido (m²)"), ("fuera_de_imagen_m2", "Fuera de imagen (m²)"),
    ("banqueta", "Banqueta (m²)"), ("camellon", "Camellón (m²)"),
    ("vegetacion", "Vegetación (m²)"), ("otro", "Otro (m²)"),
    ("cobertura_imagen_pct", "Cobertura de imagen (%)"), ("fuente_imagen", "Fuente"),
    ("licencia_imagen", "Licencia"), ("fecha_imagen", "Fecha"), ("gsd_m", "GSD (m)"),
    ("modelo", "Modelo"), ("version", "Versión"), ("error", "Error"),
]  # fmt: skip


COLUMNAS_CONTEXTO = [
    ("asfalto_directo_m2", "Directo (m²)"), ("asfalto_inferido_m2", "Inferido (m²)"),
    ("por_sombra", "Por sombra (m²)"), ("por_vehiculo", "Por vehículo (m²)"),
    ("por_follaje", "Por follaje (m²)"), ("por_multitemporal", "Multitemporal (m²)"),
    ("recuperado_multitemporal_m2", "Recuperado multitemporal (m²)"),
    ("fechas_multitemporal", "Fechas multitemporal"),
    ("asfalto_total_m2", "Total contextual (m²)"), ("incierto_m2", "Incierto (m²)"),
    ("excluido_m2", "Excluido (m²)"),
]


def desglose_contextual(v: dict) -> dict:
    desglose = v.get("desglose_inferido_m2") or v.get("asfalto_inferido_desglose_m2") or v.get(
        "desglose_inferido"
    )
    return (desglose if isinstance(desglose, dict) else {}) | v


def _hoja_medicion(wb: Workbook, medicion: dict) -> None:
    ws = wb.create_sheet("Medición IA")
    columnas = COLUMNAS_MEDICION
    if any("asfalto_total_m2" in v or "asfalto_directo_m2" in v for v in medicion["vialidades"]):
        columnas = COLUMNAS_MEDICION + COLUMNAS_CONTEXTO
    ws.append([titulo for _, titulo in columnas])
    for celda in ws[1]:
        celda.font = Font(bold=True)
    for v in medicion["vialidades"]:
        datos = desglose_contextual(v) | v.get("excluidas_m2", {})
        if isinstance(datos.get("fechas_multitemporal"), list):
            datos["fechas_multitemporal"] = ", ".join(map(str, datos["fechas_multitemporal"]))
        ws.append([datos.get(campo) for campo, _ in columnas])
        for celda in ws[ws.max_row]:
            if isinstance(celda.value, str):
                celda.data_type = "s"
    ws.freeze_panes = "C2"


COLUMNAS_PROGRAMA = [
    ("nombre", "Vialidad"), ("superficie_carpeta_m2", "Carpeta (m²)"), ("bacheo_m2", "A bachear (m²)"),
    ("mezcla_m3", "Mezcla (m³)"), ("toneladas", "Mezcla (t)"), ("costo_por_tonelada", "Costo por tonelaje"),
    ("costo_por_m2", "Costo por superficie"), ("dias", "Días"),
]  # fmt: skip

PARAMETROS_PROGRAMA = [
    ("porcentaje_danado", "Carpeta dañada (%)"), ("espesor_cm", "Espesor (cm)"),
    ("densidad_t_m3", "Densidad (t/m³)"), ("precio_por_tonelada", "Precio por tonelada"),
    ("precio_por_m2", "Precio por m²"), ("rendimiento_m2_dia_cuadrilla", "Rendimiento (m²/día/cuadrilla)"),
    ("cuadrillas", "Cuadrillas"),
]  # fmt: skip


def _hoja_programa(wb: Workbook, programa: dict) -> None:
    ws = wb.create_sheet("Programa de bacheo")
    ws.append(["Base de superficie", programa.get("base")])
    for campo, titulo in PARAMETROS_PROGRAMA:
        ws.append([titulo, programa["parametros"][campo]])
    ws.append([])
    ws.append([titulo for _, titulo in COLUMNAS_PROGRAMA])
    for celda in ws[ws.max_row]:
        celda.font = Font(bold=True)
    ws.freeze_panes = f"B{ws.max_row + 1}"
    for vialidad in [*programa["vialidades"], {"nombre": "Total", **programa["totales"]}]:
        ws.append([vialidad.get(campo) for campo, _ in COLUMNAS_PROGRAMA])
        ws.cell(ws.max_row, 1).data_type = "s"


def a_xlsx(resultado: dict, ruta: str | Path) -> None:
    wb = Workbook()
    if resultado.get("tipo") == "medicion_imagen":
        _hoja_medicion(wb, resultado)
        wb.remove(wb.active)
    elif "medicion_ia" in resultado:
        _hoja_estimacion(wb, resultado["estimacion_cartografica"], "Estimación cartográfica")
        _hoja_medicion(wb, resultado["medicion_ia"])
    else:
        _hoja_estimacion(wb, resultado, "Resumen")
    fuentes = ((resultado["estimacion_cartografica"], "Estimación cartográfica"),
               (resultado["medicion_ia"], "Medición IA")) if "medicion_ia" in resultado else (
        (resultado, "Medición IA" if resultado.get("tipo") == "medicion_imagen" else
         "Estimación cartográfica"),
    )
    filas = [
        (metodo, v["nombre_consultado"], c["automatico_m2"], c["corregido_m2"], c["delta_pct"])
        for fuente, metodo in fuentes for v in fuente["vialidades"] if (c := v.get("correccion_superficie"))
    ]
    if filas:
        ws = wb.create_sheet("Correcciones manuales")
        ws.append(["Método", "Vialidad", "Pavimento automático (m²)", "Pavimento corregido (m²)", "Δ %"])
        for fila in filas:
            ws.append(fila)
            ws.cell(ws.max_row, 2).data_type = "s"
    if "programa_bacheo" in resultado:
        _hoja_programa(wb, resultado["programa_bacheo"])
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
