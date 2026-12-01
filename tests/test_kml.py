from xml.etree import ElementTree as ET

from platinus.kml import to_kml

NS = {"k": "http://www.opengis.net/kml/2.2"}
EXTERIOR = [[-111, 29], [-110, 29], [-111, 30], [-111, 29]]
HUECO = [[-110.9, 29.1], [-110.9, 29.2], [-110.8, 29.1], [-110.9, 29.1]]


def test_kml_exporta_multigeometria_segmentos_y_extremos():
    datos = {
        "vialidades": [{
            "nombre_osm": "México & Sonora",
            "neta_asfalto_m2": 60,
            "geometria": {"type": "MultiPolygon", "coordinates": [[EXTERIOR, HUECO[::-1]], [EXTERIOR]]},
            "segmentos": [{
                "id": "w123",
                "ancho_m": 6.5,
                "carriles": 2,
                "area_m2": 65,
                "geometry": {"type": "Polygon", "coordinates": [EXTERIOR]},
            }],
            "inicio": {"type": "Point", "coordinates": [-111, 29]},
            "fin": {"type": "Point", "coordinates": [-110, 29]},
        }],
        "totales": {"neta_asfalto_m2": 60},
    }

    raiz = ET.fromstring(to_kml(datos))
    assert raiz.tag == f"{{{NS['k']}}}kml"
    documentos = raiz.findall("k:Document", NS)
    assert len(documentos) == 1
    documento = documentos[0]
    assert documento.findtext("k:Style/k:PolyStyle/k:color", namespaces=NS) == "80ff0000"
    carpetas = documento.findall("k:Folder", NS)
    assert len(carpetas) == 1
    assert carpetas[0].findtext("k:name", namespaces=NS) == "México & Sonora"

    neto, segmento, inicio, fin = carpetas[0].findall("k:Placemark", NS)
    assert neto.findtext("k:styleUrl", namespaces=NS) == "#asfalto-neto"
    assert len(neto.findall("k:MultiGeometry/k:Polygon", NS)) == 2
    interiores = neto.findall(".//k:innerBoundaryIs/k:LinearRing/k:coordinates", NS)
    assert len(interiores) == 1
    assert interiores[0].text == "-110.9,29.1 -110.9,29.2 -110.8,29.1 -110.9,29.1"
    assert segmento.find("k:Polygon", NS) is not None
    assert segmento.findtext("k:name", namespaces=NS) == "w123"
    assert {
        dato.attrib["name"]: dato.findtext("k:value", namespaces=NS)
        for dato in segmento.findall("k:ExtendedData/k:Data", NS)
    } == {"ancho_m": "6.5", "carriles": "2", "area_m2": "65"}
    assert inicio.findtext("k:Point/k:coordinates", namespaces=NS) == "-111,29"
    assert fin.findtext("k:Point/k:coordinates", namespaces=NS) == "-110,29"


def test_kml_conserva_vialidades_sin_asfalto_o_no_encontradas():
    datos = {"vialidades": [
        {"nombre_osm": "Concreto", "geometria": {"type": "Polygon", "coordinates": []}},
        {"encontrada": False, "nombre_consultado": "Ausente", "advertencias": ["Sin resultados"]},
    ]}
    raiz = ET.fromstring(to_kml(datos))
    concreto, ausente = raiz.findall(".//k:Folder", NS)
    assert concreto.findtext("k:name", namespaces=NS) == "Concreto"
    assert concreto.find(".//k:Polygon", NS) is None
    assert ausente.findtext("k:name", namespaces=NS) == "Ausente"
    assert ausente.findtext("k:description", namespaces=NS) == "Sin resultados"
    assert ausente.find("k:Placemark", NS) is None
