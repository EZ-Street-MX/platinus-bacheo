"""Medición unificada: imagen donde hay, estimación con intervalo donde no; sin doble conteo (sin red)."""

import json
from xml.etree import ElementTree as ET

import numpy as np
import pytest

rasterio = pytest.importorskip("rasterio")
from rasterio.transform import from_origin  # noqa: E402

from platinus import config, kml, unificada  # noqa: E402

from .sintetico import X0, Y0, fetch_falso  # noqa: E402

GSD = 0.5
NS = {"k": "http://www.opengis.net/kml/2.2"}


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RUTA_CALIBRACION_ESTIMADO", tmp_path / "calib.json")
    return tmp_path


def _registrar(carpeta, x_ini=X0 - 100.0, x_fin=X0 + 500.0, nombre="a", pavimento_fin=None, historica=False):
    """Ortofoto sintética: suelo saturado + dos calzadas de 7 m (ejes Y0±10) desde X0 hasta x_fin."""
    carpeta.mkdir(exist_ok=True)
    y_max = Y0 + 100.0
    w, h = int((x_fin - x_ini) / GSD), int(200 / GSD)
    rgb = np.empty((h, w, 3), np.uint8)
    rgb[:] = (180, 150, 110)
    col = lambda x: int(round((x - x_ini) / GSD))  # noqa: E731
    fila = lambda y: int(round((y_max - y) / GSD))  # noqa: E731
    ultima_columna = col(x_fin if pavimento_fin is None else pavimento_fin)
    for yc in (Y0 + 10, Y0 - 10):
        rgb[fila(yc + 3.5) : fila(yc - 3.5), col(X0) : ultima_columna] = 70
    tif = carpeta / f"{nombre}.tif"
    with rasterio.open(
        tif, "w", driver="GTiff", height=h, width=w, count=3, dtype="uint8", crs="EPSG:32612",
        transform=from_origin(x_ini, y_max, GSD, GSD),
    ) as dst:  # fmt: skip
        dst.write(np.moveaxis(rgb, -1, 0))
    tif.with_suffix(".json").write_text(
        json.dumps({
            "id": nombre,
            "fuente": "sintetico",
            "licencia": "INEGI-libre-uso" if historica else "CC0",
            "fecha": "2010-01-01" if historica else "2026-01-01",
        })
    )


def test_mitad_medida_mitad_estimada_sin_doble_conteo(entorno):
    _registrar(entorno / "orto")
    r = unificada.medir_vialidad("Bulevar Prueba", fetch=fetch_falso, carpeta=entorno / "orto")
    v = r["vialidades"][0]
    m2 = v["m2_por_categoria"]
    assert set(m2) == {"medido", "inferido", "estimado", "incierto"}
    assert m2["medido"] == pytest.approx(7000, rel=0.06)
    # OSM: una calzada «asphalt» y otra «paved» (no confirmada): fuera de la imagen 3500 + 3500 incierto
    assert m2["estimado"] == pytest.approx(3500, rel=0.06)
    assert m2["estimado"] + m2["incierto"] == pytest.approx(7000, rel=0.06)
    assert v["cobertura_imagen_pct"] == pytest.approx(50, abs=5)
    inc = v["geometrias_categorias"]["incierto"]  # contrato del mapa: FeatureCollection con causa
    assert inc["type"] == "FeatureCollection" and inc["features"]
    assert sum(f["properties"]["area_m2"] for f in inc["features"]) == pytest.approx(m2["incierto"], rel=0.01)
    assert all({"causa", "metodos", "confianza"} <= set(f["properties"]) for f in inc["features"])
    assert v["incierto_causas_m2"]
    assert v["rango_no_confirmado_m2"] == [m2["incierto"]] * 2
    assert v["rango_no_confirmado_m2"] != v["rango_bruta_m2"]
    lo, hi = v["estimado_intervalo_m2"]
    assert lo < m2["estimado"] < hi
    assert hi == pytest.approx(m2["estimado"] * config.EST_FACTOR_SUPERIOR, rel=0.01) or hi > m2["estimado"]
    # sin doble conteo: las geometrías por categoría son disjuntas y suman el total
    from platinus import geo  # noqa: F401
    from platinus.unificada import _a_utm

    g = {k: _a_utm(x) for k, x in v["geometrias_categorias"].items() if k != "excluido"}
    assert g["medido"].intersection(g["estimado"]).area < 1.0
    assert g["medido"].union(g["inferido"]).intersection(g["estimado"]).area < 1.0
    assert v["neta_asfalto_m2"] == pytest.approx(m2["medido"] + m2["inferido"] + m2["estimado"], abs=0.1)
    assert v["fuentes"][-1].startswith("Imagen: sintetico") and any("estimad" in a for a in v["advertencias"])
    assert r["totales"]["neta_asfalto_m2"] == v["neta_asfalto_m2"]


def test_sin_imagen_todo_estimado_con_intervalo(entorno):
    r = unificada.medir_auto(["Bulevar Prueba"], fetch=fetch_falso, carpeta=entorno / "vacia")
    v = r["vialidades"][0]
    assert v["m2_por_categoria"]["medido"] == 0 and v["cobertura_imagen_pct"] == 0
    assert v["m2_por_categoria"]["estimado"] == v["neta_asfalto_m2"] > 0
    assert any("no es una medición" in a for a in v["advertencias"])
    assert r["totales"]["m2_por_categoria"]["estimado"] == v["m2_por_categoria"]["estimado"]


def test_vialidad_inexistente_no_rompe(entorno):
    vacio = lambda _q: {"osm3s": {"timestamp_osm_base": "2026-01-01T00:00:00Z"}, "elements": []}  # noqa: E731
    r = unificada.medir_auto(["Calle Fantasma XYZ"], fetch=vacio, carpeta=entorno)
    assert r["vialidades"][0]["encontrada"] is False


def test_calibracion_con_dos_tramos(entorno):
    c0 = unificada.calibrar_estimado([])
    assert c0["n_tramos"] == 1 and c0["factor_superior"] == pytest.approx(1 / (1 - 0.496), rel=1e-3)
    c = unificada.calibrar_estimado([
        {"nombre": "Tramo A", "imagen_m2": 1500.0, "estimado_m2": 1000.0},
        {"nombre": "Tramo B", "imagen_m2": 3000.0, "estimado_m2": 1000.0},
    ])  # fmt: skip
    assert c["n_tramos"] == 3 and c["n_tramos_medidos"] == 2
    assert c["factor_superior"] == pytest.approx(3.0)  # máximo con n<5
    assert unificada.factores_estimado()[1] == pytest.approx(3.0)
    assert (entorno / "calib.json").is_file()
    # un tramo medido de nuevo con el mismo nombre reemplaza a la semilla y al anterior
    c2 = unificada.calibrar_estimado(
        [{"nombre": "Periférico Sur", "imagen_m2": 1100.0, "estimado_m2": 1000.0}]
    )
    assert c2["n_tramos"] == 3 and c2["factor_superior"] == pytest.approx(3.0)
    c3 = unificada.calibrar_estimado([{"nombre": "Tramo B", "imagen_m2": 1200.0, "estimado_m2": 1000.0}])
    assert c3["factor_superior"] == pytest.approx(1.5)


def test_la_medicion_alimenta_la_calibracion(entorno):
    _registrar(entorno / "orto")
    unificada.medir_vialidad("Bulevar Prueba", fetch=fetch_falso, carpeta=entorno / "orto")
    c = json.loads((entorno / "calib.json").read_text())
    assert c["n_tramos_medidos"] == 1 and c["n_tramos"] == 2  # + semilla Periférico Sur
    assert 0.5 < c["tramos"]["bulevar prueba"]["ratio"] < 1.5  # ≈ 1 en la sintética


def test_kml_categorias_areas_suman_total(entorno):
    _registrar(entorno / "orto")
    res = unificada.medir_auto(["Bulevar Prueba"], fetch=fetch_falso, carpeta=entorno / "orto")
    v = res["vialidades"][0]
    raiz = ET.fromstring(kml.to_kml(res))
    carpetas = {f.findtext("k:name", namespaces=NS): f for f in raiz.iterfind(".//k:Folder/k:Folder", NS)}
    assert any(n.startswith("Medido") for n in carpetas) and any(n.startswith("Estimado") for n in carpetas)
    areas, intervalo = {}, None
    for pm in raiz.iterfind(".//k:Placemark", NS):
        d = {
            x.attrib["name"]: x.findtext("k:value", namespaces=NS)
            for x in pm.iterfind("k:ExtendedData/k:Data", NS)
        }
        if "categoria" in d:
            areas[d["categoria"]] = float(d["area_m2"])
            assert d["fuente"] and d["modo"] and d["fecha"]
            if d["categoria"] == "estimado":
                intervalo = (float(d["intervalo_min_m2"]), float(d["intervalo_max_m2"]))
    assert intervalo == tuple(v["estimado_intervalo_m2"])
    assert areas["medido"] + areas.get("inferido", 0) + areas["estimado"] == pytest.approx(
        v["neta_asfalto_m2"], abs=0.1
    )
    exc = next((f for n, f in carpetas.items() if n.startswith("Excluido")), None)
    if exc is not None:
        assert exc.findtext("k:visibility", namespaces=NS) == "0"
    assert len(raiz.findall(".//k:Style[@id='cat-medido']/k:PolyStyle/k:color", NS)) == 1
    import io
    import zipfile

    z = zipfile.ZipFile(io.BytesIO(kml.to_kmz(res)))
    assert ET.fromstring(z.read("doc.kml")).tag.endswith("kml")


def test_api_medir_auto_y_kmz(entorno, monkeypatch):
    from fastapi.testclient import TestClient

    from platinus import api

    _registrar(entorno / "orto")
    original = unificada.medir_auto
    monkeypatch.setattr(
        unificada, "medir_auto", lambda n, **kw: original(n, fetch=fetch_falso, carpeta=entorno / "orto")
    )
    c = TestClient(api.app)
    r = c.get("/api/medir_auto", params={"nombres": ["Bulevar Prueba"]})
    assert r.status_code == 200 and r.json()["vialidades"][0]["m2_por_categoria"]["medido"] > 0
    k = c.get("/api/medir_auto/Bulevar Prueba.kmz")
    assert k.status_code == 200 and k.content[:2] == b"PK"


def test_inegi_historica_sin_calzada_visible_en_media_imagen(entorno):
    ortos = entorno / "orto"
    _registrar(ortos, x_fin=X0 + 1000, pavimento_fin=X0 + 500, historica=True)
    v = unificada.medir_vialidad("Bulevar Prueba", fetch=fetch_falso, carpeta=ortos)["vialidades"][0]
    m2 = v["m2_por_categoria"]
    assert m2["medido"] == pytest.approx(7000, rel=0.06)
    assert m2["incierto"] == pytest.approx(7000, rel=0.06)
    assert m2["estimado"] < 1
    assert any("posible obra posterior" in a for a in v["advertencias"])
    calib = json.loads((entorno / "calib.json").read_text())
    assert calib["tramos"]["bulevar prueba"]["estimado_m2"] == pytest.approx(7000, rel=0.06)


def test_historica_distingue_vacio_de_imagen_sin_calzada(entorno):
    from shapely.geometry import box

    from platinus import corridor, geo

    corr = corridor.identificar("Bulevar Prueba", fetch=fetch_falso)
    zona_actual = box(X0, Y0 - 14, X0 + 1000, Y0 + 14)
    # Izquierda: imagen clasificada sin pavimento. Derecha: no hay dato.
    tierra = box(X0 - 1, Y0 - 15, X0 + 500, Y0 + 15)
    r = {"geometrias_clases": {"otro": geo.a_geojson(tierra)}}
    dudosa = unificada._tramos_sin_evidencia(corr, zona_actual, r)
    assert dudosa.intersection(box(X0, Y0 - 15, X0 + 500, Y0 + 15)).area > 5000
    assert dudosa.intersection(box(X0 + 501, Y0 - 15, X0 + 1000, Y0 + 15)).is_empty


def test_lote_sin_calibrar_conserva_areas_repetibles(entorno):
    carpeta = entorno / "orto"
    _registrar(carpeta)
    kwargs = {"fetch": fetch_falso, "carpeta": carpeta, "registrar_calibracion": False}
    a = unificada.medir_auto("Bulevar Prueba", **kwargs)
    b = unificada.medir_auto("Bulevar Prueba", **kwargs)
    assert a["vialidades"][0]["m2_por_categoria"] == b["vialidades"][0]["m2_por_categoria"]
    assert not (entorno / "calib.json").exists()
