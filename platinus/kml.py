"""Exporta resultados de análisis como KML 2.2 en WGS84."""

import io
import zipfile
from xml.etree import ElementTree as ET

from . import geo

_NS = "http://www.opengis.net/kml/2.2"


def _texto(padre: ET.Element, etiqueta: str, valor: object) -> ET.Element:
    elemento = ET.SubElement(padre, etiqueta)
    elemento.text = str(valor)
    return elemento


def _coordenadas(padre: ET.Element, posiciones: list | tuple) -> None:
    _texto(padre, "coordinates", " ".join(",".join(map(str, punto)) for punto in posiciones))


def _orientar(anillo: list | tuple, *, antihorario: bool) -> list | tuple:
    if not anillo:
        return anillo
    x0, y0 = anillo[0][:2]
    area_doble = sum(
        (a[0] - x0) * (b[1] - y0) - (b[0] - x0) * (a[1] - y0)
        for a, b in zip(anillo, anillo[1:], strict=False)
    )
    return anillo if (area_doble > 0) == antihorario else anillo[::-1]


def _geometria(padre: ET.Element, geojson: dict | None) -> None:
    if not geojson or not geojson.get("coordinates"):
        return
    tipo = geojson["type"]
    coordenadas = geojson["coordinates"]
    if tipo == "Point":
        _coordenadas(ET.SubElement(padre, "Point"), [coordenadas])
    elif tipo == "LineString":
        _coordenadas(ET.SubElement(padre, "LineString"), coordenadas)
    elif tipo == "Polygon":
        poligono = ET.SubElement(padre, "Polygon")
        for indice, anillo in enumerate(a for a in coordenadas if a):
            limite = ET.SubElement(poligono, "innerBoundaryIs" if indice else "outerBoundaryIs")
            _coordenadas(ET.SubElement(limite, "LinearRing"), _orientar(anillo, antihorario=indice == 0))
    elif tipo == "MultiPolygon":
        multi = ET.SubElement(padre, "MultiGeometry")
        for poligono in coordenadas:
            _geometria(multi, {"type": "Polygon", "coordinates": poligono})
    else:
        raise ValueError(f"Geometría KML no contemplada: {tipo}")


def _marcador(carpeta: ET.Element, nombre: str) -> ET.Element:
    marcador = ET.SubElement(carpeta, "Placemark")
    _texto(marcador, "name", nombre)
    return marcador


def _datos(marcador: ET.Element, fila: dict, campos: tuple[str, ...]) -> None:
    datos = ET.SubElement(marcador, "ExtendedData")
    for campo in campos:
        dato = ET.SubElement(datos, "Data", {"name": campo})
        valor = fila.get(campo)
        _texto(dato, "value", "" if valor is None else valor)


# Colores KML (aabbggrr): relleno semitransparente + borde opaco. Orden de carpetas = orden de revisión.
_CATEGORIAS_KML = (
    ("medido", "Medido (imagen directa)", "8000b300", "ff00b300"),
    ("inferido", "Inferido (sombra/vehículo/follaje)", "8000ffff", "ff00d7d7"),
    ("estimado", "Estimado (carriles × ancho, NO medición)", "80fadc87", "ffe6a050"),
    ("incierto", "Incierto", "80999999", "ff666666"),
    ("excluido", "Excluido (desactivado por defecto)", "800000ff", "ff0000cc"),
)
_BORDES_KML = {"fiable": "ff00ff00", "interpolado": "ff00ffff"}


def _estilos_categorias(documento: ET.Element) -> None:
    for clave, _, relleno, borde in _CATEGORIAS_KML:
        estilo = ET.SubElement(documento, "Style", {"id": f"cat-{clave}"})
        linea = ET.SubElement(estilo, "LineStyle")
        _texto(linea, "color", borde)
        _texto(linea, "width", 1.5)
        _texto(ET.SubElement(estilo, "PolyStyle"), "color", relleno)
    for estado, color in _BORDES_KML.items():
        linea = ET.SubElement(ET.SubElement(documento, "Style", {"id": f"borde-{estado}"}), "LineStyle")
        _texto(linea, "color", color)
        _texto(linea, "width", 3)


def _carpetas_unificadas(carpeta: ET.Element, v: dict) -> None:
    """Una subcarpeta por categoría (+ bordes de imagen) con área, fuente, fecha, modo e intervalo."""
    m2 = v.get("m2_por_categoria", {})
    meta = v.get("categorias_meta", {})
    for clave, titulo, _, _ in _CATEGORIAS_KML:
        geom = geo.geometria_plana(v["geometrias_categorias"].get(clave))
        if not geom:
            continue
        sub = ET.SubElement(carpeta, "Folder")
        _texto(sub, "name", titulo)
        if clave == "excluido":
            _texto(sub, "visibility", 0)
        marcador = _marcador(sub, titulo)
        _texto(marcador, "styleUrl", f"#cat-{clave}")
        if clave == "excluido":
            _texto(marcador, "visibility", 0)
        info = meta.get(clave, {})
        fila = {
            "categoria": clave, "area_m2": m2.get(clave, v.get(f"{clave}_m2")), "modo": info.get("modo"),
            "fuente": info.get("fuente"), "fecha": info.get("fecha"),
        }  # fmt: skip
        campos = ["categoria", "area_m2", "modo", "fuente", "fecha"]
        if clave == "estimado" and v.get("estimado_intervalo_m2"):
            fila["intervalo_min_m2"], fila["intervalo_max_m2"] = v["estimado_intervalo_m2"]
            campos += ["intervalo_min_m2", "intervalo_max_m2"]
        desc = "; ".join(f"{c}: {fila[c]}" for c in campos if fila.get(c) is not None)
        _texto(marcador, "description", desc)
        _datos(marcador, fila, tuple(campos))
        _geometria(marcador, geom)
    bordes = [
        f for f in v.get("bordes_imagen", {}).get("features", [])
        if f.get("properties", {}).get("estado") in _BORDES_KML
    ]  # fmt: skip
    if bordes:
        sub = ET.SubElement(carpeta, "Folder")
        _texto(sub, "name", "Bordes medidos en imagen (fiable / interpolado)")
        for f in bordes:
            estado = f["properties"]["estado"]
            marcador = _marcador(sub, f"borde {f['properties'].get('lado', '')} {estado}")
            _texto(marcador, "styleUrl", f"#borde-{estado}")
            _datos(
                marcador, {"estado": estado, "via_id": f["properties"].get("via_id")}, ("estado", "via_id")
            )
            _geometria(marcador, f["geometry"])


def to_kml(resultado: dict) -> str:
    """Convierte el resultado de `pipeline.analyze` en un documento KML."""
    raiz = ET.Element("kml", {"xmlns": _NS})
    documento = ET.SubElement(raiz, "Document")
    _texto(documento, "name", "PLATINUS")
    estilo = ET.SubElement(documento, "Style", {"id": "asfalto-neto"})
    # KML almacena colores en orden alfa, azul, verde, rojo.
    _texto(ET.SubElement(estilo, "PolyStyle"), "color", "80ff0000")
    estilo_segmento = ET.SubElement(documento, "Style", {"id": "segmento"})
    _texto(ET.SubElement(estilo_segmento, "LineStyle"), "color", "99000000")
    _texto(ET.SubElement(estilo_segmento, "PolyStyle"), "fill", 0)

    _estilos_categorias(documento)

    for vialidad in resultado["vialidades"]:
        carpeta = ET.SubElement(documento, "Folder")
        _texto(carpeta, "name", vialidad.get("nombre_osm") or vialidad["nombre_consultado"])
        if vialidad.get("encontrada") is False:
            _texto(carpeta, "description", "\n".join(vialidad.get("advertencias", [])))
            continue

        if vialidad.get("geometrias_categorias"):  # resultado unificado: carpetas por categoría
            _carpetas_unificadas(carpeta, vialidad)
            for campo, etiqueta in (("inicio", "Inicio"), ("fin", "Fin")):
                if vialidad.get(campo):
                    _geometria(_marcador(carpeta, etiqueta), vialidad[campo])
            continue

        neto = _marcador(carpeta, "Asfalto neto")
        _texto(neto, "styleUrl", "#asfalto-neto")
        _datos(neto, vialidad, ("neta_asfalto_m2",))
        _geometria(neto, vialidad.get("geometria"))

        for segmento in vialidad.get("segmentos", []):
            marcador = _marcador(carpeta, str(segmento["id"]))
            _texto(marcador, "styleUrl", "#segmento")
            _datos(marcador, segmento, ("ancho_m", "carriles", "area_m2"))
            _geometria(marcador, segmento.get("geometry"))

        for campo, etiqueta in (("inicio", "Inicio"), ("fin", "Fin")):
            punto = vialidad.get(campo)
            if punto:
                _geometria(_marcador(carpeta, etiqueta), punto)

    return ET.tostring(raiz, encoding="utf-8", xml_declaration=True).decode("utf-8")


def to_kmz(resultado: dict) -> bytes:
    """KMZ (zip con doc.kml) del mismo contenido que `to_kml`."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", to_kml(resultado))
    return buf.getvalue()
