import csv
import json
from xml.etree import ElementTree as ET

import pytest
from shapely.geometry import LineString, Point, box, mapping

from scripts import exportar_ciudad as ciudad


def _guardar(ruta, dato):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(dato), encoding="utf-8")


def _feature(geom, **propiedades):
    return {"type": "Feature", "geometry": mapping(geom), "properties": propiedades}


def _coleccion(*features):
    return {"type": "FeatureCollection", "features": features}


def test_exporta_cinco_capas_con_datos_y_vacios(tmp_path):
    fiona = pytest.importorskip("fiona")
    origen = tmp_path / "resultados"
    destino = tmp_path / "exportes"
    resumen = tmp_path / "ciudad.csv"
    poligono = box(-111.0, 29.0, -110.999, 29.0001)
    linea = LineString([(-111.0, 29.00005), (-110.999, 29.00005)])
    _guardar(origen / "nuevo/boulevard-prueba.json", {"vialidades": [{
        "m2_por_categoria": {"medido": 90, "inferido": 0, "estimado": 0, "incierto": 10},
        "categorias_meta": {"medido": {"fuente": "INEGI", "fecha": "2010"}},
        "geometrias_categorias": {
            "medido": mapping(poligono),
            "incierto": _coleccion(_feature(poligono, causa="sombra", confianza=0.6)),
        },
    }]})
    _guardar(
        origen / "mapillary/boulevard-prueba.geojson",
        _coleccion(_feature(linea, ancho_m=12, fecha_mas_reciente="2024-06-01")),
    )
    _guardar(
        origen / "mapillary/boulevard-prueba_cobertura.geojson",
        _coleccion(_feature(Point(-111, 29), con_foto=True), _feature(Point(-111, 29.001), con_foto=False)),
    )
    vias = ("Bulevar Prueba", "Sin datos")
    ciudad.exportar(origen, destino, resumen, vias)
    paquete = destino / "platinus_hermosillo.gpkg"
    assert fiona.listlayers(paquete) == list(ciudad.CAPAS)
    with fiona.open(paquete, layer="incierto_causas") as capa:
        assert capa.crs.to_epsg() == 4326
        assert next(iter(capa))["properties"]["confianza"] == pytest.approx(0.6)
    with fiona.open(paquete, layer="cambio_sentinel2") as capa:
        assert len(capa) == 0
    with resumen.open(encoding="utf-8") as archivo:
        a, b = csv.DictReader(archivo)
    assert (a["pct_incierto"], a["causa_dominante"], a["pct_cobertura_fotos_2023"]) == (
        "10.0", "sombra", "50.0",
    )
    assert a["ancho_mediano_fotos_m"] == "12"
    assert float(a["ancho_mediano_2010_m"]) > 10
    assert a["fecha_motor"] == "2010"
    assert a["fecha_fotos"] == "2024-06-01"
    assert a["pct_tramos_posible_cambio"] == b["medido_m2"] == ""
    tierra = ET.parse(destino / "platinus_hermosillo.kml")
    ns = {"k": "http://www.opengis.net/kml/2.2"}
    assert tierra.find(".//k:Style[@id='estimado']/k:LineStyle/k:color", ns).text == "ff248af0"
    assert len(tierra.findall(".//k:Placemark/k:Point", ns)) == 2

    _guardar(
        origen / "sentinel2/boulevard-prueba.geojson",
        _coleccion(
            _feature(linea, clase="posible_obra_nueva", fecha_antes="2016", fecha_despues="2025"),
            _feature(linea, clase="sin_cambio"), _feature(linea, clase="sin_datos"),
        ),
    )
    ciudad.exportar(origen, destino, resumen, vias)
    with resumen.open(encoding="utf-8") as archivo:
        a = next(csv.DictReader(archivo))
    assert (a["pct_tramos_posible_cambio"], a["fecha_s2_antes"], a["fecha_s2_despues"]) == (
        "50.0", "2016", "2025",
    )


def test_exportacion_vacia_no_publica_archivos(tmp_path):
    pytest.importorskip("fiona")
    with pytest.raises(ValueError, match="Sin geometrías"):
        ciudad.exportar(tmp_path, tmp_path / "salida", tmp_path / "ciudad.csv", ("Sin datos",))
    assert not (tmp_path / "salida").exists()
