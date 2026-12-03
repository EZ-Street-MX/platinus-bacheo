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
    _guardar(origen / "v5/boulevard-prueba.json", {"vialidades": [{
        "m2_por_categoria": {"medido": 120, "inferido": 0, "incierto": 3}}]})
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
    assert (a["inferior_m2_v7"], a["superior_m2_v5"], a["amplitud_pct"]) == ("90", "120", "25.0")
    assert b["inferior_m2_v7"] == ""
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


def _via_v7(nombre, medido, estimado):
    poligono = mapping(box(-110.97, 29.09, -110.969, 29.091))
    return {"vialidades": [{
        "encontrada": True, "nombre_osm": nombre, "longitud_corredor_m": 1500.0,
        "inicio": {"type": "Point", "coordinates": [-110.97, 29.09]},
        "fin": {"type": "Point", "coordinates": [-110.969, 29.091]},
        "m2_por_categoria": {"medido": medido, "estimado": estimado, "incierto": 5.0},
        "excluido_m2": 7.0,
        "categorias_meta": {
            "medido": {"fuente": "INEGI", "fecha": "2010-08-01"},
            "estimado": {"fuente": "OSM", "fecha": "según fuente"},
        },
        "geometrias_categorias": {"medido": poligono, "estimado": poligono, "incierto": None},
    }]}


def _celda_reciente(ruta):
    linea = mapping(LineString([(-110.97, 29.09), (-110.9699, 29.0901)]))
    _guardar(ruta, _coleccion(
        {"type": "Feature", "geometry": linea, "properties": {
            "way_id": 1, "nombre": "", "largo_m": 100.0, "frac_en_zona": 1.0, "area_m2": 300.0}},
        {"type": "Feature", "geometry": linea, "properties": {
            "way_id": 2, "nombre": "Calle X", "largo_m": 50.0, "area_m2": None,
            "estado": "sin_evidencia_calzada"}},
    ))


def _filas(ruta):
    return list(csv.DictReader(ruta.open(encoding="utf8")))


def test_exportar_toda_separa_fuentes_categorias_e_incrementa(tmp_path):
    pytest.importorskip("fiona")
    origen, destino = tmp_path / "r", tmp_path / "d"
    _guardar(origen / "v7" / "a.json", _via_v7("Calle A", 1000.0, 2000.0))
    _guardar(origen / "v7" / "a.meta", {"nombre": "A"})
    _guardar(origen / "v7_sinnombre" / "sin-nombre-1.json", {
        **_via_v7("", 10.0, 0.0), "sin_nombre": {"id": "sin-nombre-1"}})
    _celda_reciente(origen / "reciente_ciudad" / "celda_0_1.geojson")
    informe = ciudad.exportar_toda(origen, destino, procesos=1)
    assert informe["v7"]["medido"] == 1 and informe["v7"]["estimado"] == 1
    assert informe["reciente_ciudad"]["estimado"] == 1 and informe["reciente_ciudad"]["incierto"] == 1
    assert informe["reciente_ciudad_2010_2017"] == "sin carpeta"
    fila = _filas(destino / "vias_v7.csv")[0]
    assert fila["medido_m2"] == "1000.0" and fila["estimado_m2"] == "2000.0"
    assert fila["km"] == "1.5" and "2010-08-01" in fila["fecha"]
    reciente = {f["vialidad"]: f for f in _filas(destino / "vias_reciente_ciudad.csv")}
    assert reciente["way_1"]["estimado_m2"] == "300.0"
    assert reciente["Calle X"]["km_sin_evidencia"] == "0.05"
    assert _filas(destino / "vias_v7_sinnombre.csv")[0]["vialidad"] == "sin-nombre-1"
    v7 = [t for t in _filas(destino / "totales_celda_1km.csv") if t["fuente"] == "v7"]
    assert len(v7) == 1 and v7[0]["medido_m2"] == "1000.0" and v7[0]["estimado_m2"] == "2000.0"
    ET.parse(destino / "v7.kml")
    antes = (destino / "v7.gpkg").stat().st_mtime_ns
    assert ciudad.exportar_toda(origen, destino, procesos=1)["v7"] == "sin cambios"
    assert (destino / "v7.gpkg").stat().st_mtime_ns == antes
    _guardar(origen / "v7" / "a.json", _via_v7("Calle A", 1100.0, 2000.0))
    assert ciudad.exportar_toda(origen, destino, procesos=1)["v7"] != "sin cambios"
    assert _filas(destino / "vias_v7.csv")[0]["medido_m2"] == "1100.0"
