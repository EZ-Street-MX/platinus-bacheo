"""Reporte PDF de un proyecto guardado."""

import math
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from .budget import ParametrosBacheo, calcular_programa
from .export import COLUMNAS_CONTEXTO, desglose_contextual

_BASES = {
    "estimacion": ("result", "neta_asfalto_m2", "Estimación cartográfica"),
    "medicion": ("medicion", "asfalto_m2", "Medición IA"),
    "medicion_total": ("medicion", "asfalto_total_m2", "Medición IA · Total"),
    "medicion_directa": ("medicion", "asfalto_directo_m2", "Medición IA · Solo directo"),
}


def _vialidades(datos, modalidad):
    return {
        v["nombre_consultado"]: v
        for v in (datos.get(modalidad) or {}).get("vialidades", [])
        if isinstance(v.get("nombre_consultado"), str)
        and not v.get("error")
        and v.get("encontrada") is not False
    }


def _numero(valor):
    if type(valor) in (float, int):
        try:
            if math.isfinite(valor):
                return f"{valor:,.2f}"
        except OverflowError:
            pass
    return "—"


def generar(proyecto: dict) -> bytes:
    datos = proyecto["datos"]
    out = BytesIO()
    doc = SimpleDocTemplate(out, title=f"PLATINUS - {proyecto['nombre']}", topMargin=45, bottomMargin=40)
    estilos = getSampleStyleSheet()
    estilos["BodyText"].splitLongWords = True
    bloques = []

    def parrafo(texto, estilo="BodyText"):
        return Paragraph(escape(str(texto)), estilos[estilo])

    def agregar(texto, estilo="BodyText"):
        bloques.append(parrafo(texto, estilo))

    def tabla(encabezados, filas, anchos):
        celdas = [[parrafo(celda) for celda in fila] for fila in [encabezados, *filas]]
        t = LongTable(celdas, colWidths=[doc.width * p for p in anchos], repeatRows=1)
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dce8f6")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LINEBELOW", (0, 0), (-1, 0), 0.7, colors.HexColor("#184e83")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f6fb")]),
                ]
            )
        )
        bloques.extend([t, Spacer(1, 10)])

    agregar("PLATINUS", "Title")
    agregar(proyecto["nombre"], "Heading1")
    agregar(f"Reporte del proyecto · Versión {proyecto['version']}")
    agregar(f"Guardado {proyecto['actualizado']}")
    estimacion = _vialidades(datos, "result")
    medicion = _vialidades(datos, "medicion")
    nombres = dict.fromkeys([*datos.get("vialidades", []), *estimacion, *medicion])
    agregar(f"Vialidades en el proyecto: {len(nombres)}")
    bloques.append(PageBreak())
    agregar("Superficie asfáltica por vialidad", "Heading2")
    tabla(
        ["Vialidad", "Estimación cartográfica (m²)", "Medición IA (m²)"],
        [
            [
                n,
                _numero(estimacion.get(n, {}).get("neta_asfalto_m2")),
                _numero(medicion.get(n, {}).get("asfalto_m2")),
            ]
            for n in nombres
        ],
        [0.42, 0.29, 0.29],
    )
    agregar("— indica que ese resultado no está disponible.")

    correcciones = [
        [nombre, metodo, _numero(c["automatico_m2"]), _numero(c["corregido_m2"]), _numero(c["delta_pct"])]
        for vias, metodo in ((estimacion, "Estimación"), (medicion, "Medición IA"))
        for nombre, via in vias.items() if (c := via.get("correccion_superficie"))
    ]
    if correcciones:
        agregar("Correcciones manuales de superficie", "Heading2")
        tabla(["Vialidad", "Método", "Pavimento automático (m²)", "Pavimento corregido (m²)", "Δ %"],
              correcciones, [.25, .19, .22, .22, .12])

    contexto = [(n, desglose_contextual(v)) for n, v in medicion.items() if "asfalto_total_m2" in v]
    if contexto:
        agregar("Medición contextual por vialidad", "Heading2")
        for n, v in contexto:
            agregar(n, "Heading3")
            filas_contexto = [[t, _numero(v.get(k))] for k, t in COLUMNAS_CONTEXTO]
            tabla(["Evidencia", "Superficie"], filas_contexto, [.6, .4])

    presupuesto = datos.get("presupuesto") or {}
    if base := _BASES.get(str(presupuesto.get("base"))):
        modalidad, campo, etiqueta = base
        filas = medicion if modalidad == "medicion" else estimacion
        if campo == "asfalto_total_m2":
            filas = {n: {"asfalto_total_m2": v.get("asfalto_total_m2", v.get("asfalto_m2"))}
                    for n, v in filas.items()}
        areas = [(n, v[campo]) for n, v in filas.items() if type(v.get(campo)) in (int, float)]
        parametros = presupuesto.get("parametros") or {}
        if areas and parametros:
            agregar("Programa de bacheo", "Heading2")
            agregar(f"Base: {etiqueta}")
            try:
                p = ParametrosBacheo(**parametros)
                programa = calcular_programa(areas, p)
            except (ValueError, TypeError, OverflowError, ZeroDivisionError):
                agregar("Faltan parámetros de obra válidos para calcular el programa.")
            else:
                agregar(
                    f"Daño: {p.porcentaje_danado:g} % · Espesor: {p.espesor_cm:g} cm · "
                    f"Densidad: {p.densidad_t_m3:g} t/m³ · Cuadrillas: {p.cuadrillas}"
                )
                claves = ("bacheo_m2", "mezcla_m3", "toneladas", "costo_por_tonelada", "costo_por_m2", "dias")
                detalle = [*programa["vialidades"], {"nombre": "Total", **programa["totales"]}]
                tabla(
                    [
                        "Vialidad",
                        "Bacheo (m²)",
                        "Mezcla (m³)",
                        "Mezcla (t)",
                        "Costo por t",
                        "Costo por m²",
                        "Días",
                    ],
                    [[v["nombre"], *[_numero(v[k]) for k in claves]] for v in detalle],
                    [0.22, 0.14, 0.13, 0.12, 0.15, 0.15, 0.09],
                )
                agregar("Los costos por tonelaje y superficie son alternativas de cálculo.")

    agregar("Fuentes, licencias, advertencias y supuestos", "Heading2")
    if estimacion:
        agregar("Cartografía: © OpenStreetMap contributors, ODbL 1.0.")
    for modalidad, etiqueta in (("result", "Estimación cartográfica"), ("medicion", "Medición IA")):
        resultado = datos.get(modalidad) or {}
        if supuestos := resultado.get("supuestos"):
            agregar(f"{etiqueta} · Supuestos: {supuestos}")
        for v in resultado.get("vialidades", []):
            agregar(
                f"{etiqueta} · {v.get('nombre_osm') or v.get('nombre_consultado', 'Vialidad')}", "Heading3"
            )
            for clave, rotulo in (
                ("fuente_imagen", "Fuente de imagen"),
                ("licencia_imagen", "Licencia"),
                ("fecha_imagen", "Fecha de imagen"),
                ("gsd_m", "GSD (m/píxel)"),
                ("modelo", "Modelo"),
                ("version", "Versión"),
                ("error", "Error"),
            ):
                if v.get(clave) is not None:
                    agregar(f"{rotulo}: {v[clave]}")
            for clave, rotulo in (("fuentes", "Fuente"), ("advertencias", "Advertencia")):
                valores = v.get(clave)
                if isinstance(valores, list):
                    for valor in valores:
                        agregar(f"{rotulo}: {valor}")
            if v.get("supuestos") and v["supuestos"] != resultado.get("supuestos"):
                agregar(f"Supuestos: {v['supuestos']}")
    doc.build(bloques)
    return out.getvalue()
