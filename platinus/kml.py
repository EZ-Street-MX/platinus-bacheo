"""Exporta resultados de análisis como KML 2.2 en WGS84."""

from xml.etree import ElementTree as ET

_NS = "http://www.opengis.net/kml/2.2"


def _texto(padre: ET.Element, etiqueta: str, valor: object) -> ET.Element:
    elemento = ET.SubElement(padre, etiqueta)
    elemento.text = str(valor)
    return elemento


def _coordenadas(padre: ET.Element, posiciones: list | tuple) -> None:
    _texto(padre, "coordinates", " ".join(",".join(map(str, punto)) for punto in posiciones))


def _orientar(anillo: list | tuple, *, antihorario: bool) -> list | tuple:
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
        for indice, anillo in enumerate(coordenadas):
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

    for vialidad in resultado["vialidades"]:
        carpeta = ET.SubElement(documento, "Folder")
        _texto(carpeta, "name", vialidad.get("nombre_osm") or vialidad["nombre_consultado"])
        if vialidad.get("encontrada") is False:
            _texto(carpeta, "description", "\n".join(vialidad.get("advertencias", [])))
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
